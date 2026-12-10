"""Reference profile: normal flow for each weekday and each 5-minute time slot (BF-4).

For every (weekday, time of day) we keep the mean and the standard deviation of the flow seen
in the learning window, plus the number of samples they are based on.

Two rules the first version got wrong:
  * the "at least 4 weeks" check was applied to the whole history *before* the sliding
    window, so 30 days of history could be declared valid for a 6-week window;
  * a slot seen once got a NaN standard deviation and crashed PostgreSQL/SQLite writes.

Slots seen fewer than `min_samples` times are dropped: it is better to say "no reference"
than to build one out of a single day.
"""
import pandas as pd

MIN_DAYS = 28        # 4 weeks: below this, the profile is not reliable
MIN_SAMPLES = 2      # a slot needs at least 2 observations to be trusted


def build_profile(history: pd.DataFrame, weeks: int = 6,
                  min_days: int = MIN_DAYS, min_samples: int = MIN_SAMPLES) -> pd.DataFrame:
    """history: columns `time` (datetime) and `debit` (vehicles per 5 min).

    Only the last `weeks` weeks are used (sliding learning window, BNF-4).
    Returns a DataFrame indexed by (jour_semaine 1-7, tranche) with the columns
    debit_moyen, ecart_type, nb_echantillons.
    """
    if history.empty:
        raise ValueError("empty history")

    cutoff = history["time"].max() - pd.Timedelta(weeks=weeks)
    h = history[history["time"] > cutoff].copy()

    days = int(h["time"].dt.normalize().nunique())
    if days < min_days:
        raise ValueError(
            f"Need at least {min_days} days inside the {weeks}-week learning window "
            f"({days} found)"
        )

    h["jour_semaine"] = h["time"].dt.day_of_week + 1       # 1 = Monday ... 7 = Sunday
    h["tranche"] = h["time"].dt.floor("5min").dt.time      # 14:02 -> 14:00
    g = h.groupby(["jour_semaine", "tranche"])["debit"].agg(["mean", "std", "count"])
    g = g.rename(columns={"mean": "debit_moyen", "std": "ecart_type", "count": "nb_echantillons"})
    g = g[g["nb_echantillons"] >= min_samples]
    return g
