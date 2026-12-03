"""Reference profile: normal flow for each weekday and each 5-minute time slot (BF-4).

For every (weekday, time of day) we keep the mean and the standard deviation of the flow seen
in the learning window, plus the number of samples they are based on.
"""
import pandas as pd

MIN_DAYS = 28   # 4 weeks: below this, the profile is not reliable


def build_profile(history: pd.DataFrame, weeks: int = 6) -> pd.DataFrame:
    """history: columns `time` (datetime) and `debit` (vehicles per 5 min).

    Only the last `weeks` weeks are used (sliding learning window, BNF-4).
    Returns a DataFrame indexed by (jour_semaine 1-7, tranche) with the columns
    debit_moyen, ecart_type, nb_echantillons.
    """
    if history["time"].dt.normalize().nunique() < MIN_DAYS:
        raise ValueError(f"Need at least {MIN_DAYS} days of history for a reliable profile")

    cutoff = history["time"].max() - pd.Timedelta(weeks=weeks)
    h = history[history["time"] > cutoff].copy()           # keep only the learning window
    h["jour_semaine"] = h["time"].dt.day_of_week + 1       # 1 = Monday ... 7 = Sunday
    h["tranche"] = h["time"].dt.time                       # e.g. 08:05:00
    g = h.groupby(["jour_semaine", "tranche"])["debit"].agg(["mean", "std", "count"])
    return g.rename(columns={"mean": "debit_moyen", "std": "ecart_type", "count": "nb_echantillons"})