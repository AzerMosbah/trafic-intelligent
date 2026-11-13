"""Synthetic traffic history (fake but realistic), used to build and test the reference profile.

Why: the profile needs 4 to 8 weeks of history and we have none. We generate it.

Model (a busy road: 120 to 150 vehicles per 5-minute window):
    expected flow = smooth daily curve (weekdays: morning and evening rush; weekends: one
                    broad midday bump, slightly lower)
                    x a small random "day factor" (some days are a little busier)
    measured flow = expected flow + small random noise, rounded to whole vehicles,
                    then kept inside [FLOW_MIN, FLOW_MAX]
"""
import numpy as np
import pandas as pd

WINDOW = "5min"
FLOW_MIN, FLOW_MAX = 120, 150     # every normal window stays inside this range


def _bump(hour: np.ndarray, centre: float, width: float) -> np.ndarray:
    """Smooth bell-shaped bump: 1 at `centre`, falling to 0 around it."""
    return np.exp(-((hour - centre) / width) ** 2)


def expected_flow(hour: np.ndarray, is_weekend: np.ndarray) -> np.ndarray:
    """Average number of vehicles per 5 min at a given hour of the day (0 to 24)."""
    weekday = 127 + 8 * _bump(hour, 8.0, 1.5) + 15 * _bump(hour, 17.5, 1.8) + 4 * _bump(hour, 12.5, 2.5)
    weekend = 126 + 6 * _bump(hour, 13.0, 3.5)
    return np.where(is_weekend, weekend, weekday)


def generate_flow(start: str, days: int, seed: int = 42,
                  noise_std: float = 3.5, day_factor_std: float = 0.015) -> pd.DataFrame:
    """Return a DataFrame with columns: time, debit (vehicles per 5-min window)."""
    rng = np.random.default_rng(seed)       # fixed seed = same data every run
    times = pd.date_range(start, periods=days * 288, freq=WINDOW)   # 288 windows per day
    hour = times.hour.values + times.minute.values / 60
    is_weekend = times.day_of_week.values >= 5

    day_factor = rng.normal(1.0, day_factor_std, size=days)    # one random factor per day
    factor = np.repeat(day_factor, 288)
    mean = expected_flow(hour, is_weekend) * factor
    debit = np.rint(rng.normal(mean, noise_std)).astype(int)   # random scatter around the mean
    debit = np.clip(debit, FLOW_MIN, FLOW_MAX)                 # guarantee the 120-150 range
    return pd.DataFrame({"time": times, "debit": debit})


def add_incident(df: pd.DataFrame, start: str, end: str, drop: float = 0.85, seed: int = 7) -> pd.DataFrame:
    """Simulate an incident: between start and end, flow falls by `drop` (0.85 = 85 % less)."""
    rng = np.random.default_rng(seed)
    out = df.copy()
    mask = (out["time"] >= start) & (out["time"] < end)
    out.loc[mask, "debit"] = rng.binomial(out.loc[mask, "debit"].astype(int), 1 - drop)
    return out


if __name__ == "__main__":
    # 6 weeks of history starting on a Monday
    hist = generate_flow("2026-09-14", days=42)
    hist.to_csv("outputs/history.csv", index=False)
    print(hist.head())
    print(f"{len(hist)} windows saved to outputs/history.csv")
