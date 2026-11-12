"""Synthetic traffic history (fake but realistic), used to build and test the reference profile.

Why: the profile needs 4 to 8 weeks of history and we have none. We generate it.

Model:
    expected flow per 5-min window = smooth daily curve with two rush-hour peaks
                                     x 0.5 on weekends
                                     x a random "day factor" (some days are busier)
    measured flow = Poisson(expected flow)     <- standard model for random arrivals
"""
import numpy as np
import pandas as pd

WINDOW = "5min"


def expected_flow(hour: np.ndarray, is_weekend: np.ndarray) -> np.ndarray:
    """Average number of vehicles per 5 min at a given hour of the day (0 to 24)."""
    base = 8 + 35 * np.exp(-((hour - 8.0) / 1.5) ** 2) + 40 * np.exp(-((hour - 17.5) / 1.8) ** 2) \
        + 12 * np.exp(-((hour - 12.5) / 2.5) ** 2)          # small lunchtime bump
    return base * np.where(is_weekend, 0.5, 1.0)


def generate_flow(start: str, days: int, seed: int = 42) -> pd.DataFrame:
    """Return a DataFrame with columns: time, debit (vehicles per 5-min window)."""
    rng = np.random.default_rng(seed)       # fixed seed = same data every run
    times = pd.date_range(start, periods=days * 288, freq=WINDOW)   # 288 windows per day
    hour = times.hour.values + times.minute.values / 60
    is_weekend = times.dayofweek.values >= 5

    day_factor = rng.normal(1.0, 0.08, size=days)          # one random factor per day
    factor = np.repeat(day_factor, 288)
    lam = expected_flow(hour, is_weekend) * factor
    return pd.DataFrame({"time": times, "debit": rng.poisson(lam)})


def add_incident(df: pd.DataFrame, start: str, end: str, drop: float = 0.85, seed: int = 7) -> pd.DataFrame:
    """Simulate an incident: between start and end, flow falls by `drop` (0.85 = 85 % less)."""
    rng = np.random.default_rng(seed)
    out = df.copy()
    mask = (out["time"] >= start) & (out["time"] < end)
    out.loc[mask, "debit"] = rng.binomial(out.loc[mask, "debit"].astype(int), 1 - drop)
    return out


if __name__ == "__main__":
    # 6 weeks of history starting on a Monday, then a test week right after it
    hist = generate_flow("2026-09-14", days=42)
    hist.to_csv("outputs/history.csv", index=False)
    print(hist.head())
    print(f"{len(hist)} windows saved to outputs/history.csv")
