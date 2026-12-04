"""Gap between the measured flow and the reference profile (BF-5).

    gap = (reference - measured) / reference

    0     -> exactly normal
    0.20  -> 20 % below normal
    0.85  -> 85 % below normal
    < 0   -> busier than normal

The gap is relative (a fraction of the normal flow), so the same threshold works on a quiet
road and on a busy one.
"""
import pandas as pd


def relative_gap(reference, measured):
    """The formula. Works on single numbers or on pandas Series. `reference` must be > 0."""
    return (reference - measured) / reference


def attach_reference(flow: pd.DataFrame, profile: pd.DataFrame) -> pd.DataFrame:
    """flow: columns `time`, `debit`. Adds a `reference` column: the normal flow for the
    weekday and the 5-minute slot of each row, looked up in the profile."""
    out = flow.copy()
    out["jour_semaine"] = out["time"].dt.day_of_week + 1
    out["tranche"] = out["time"].dt.time
    out = out.join(profile[["debit_moyen"]], on=["jour_semaine", "tranche"])
    return out.rename(columns={"debit_moyen": "reference"}).drop(columns=["jour_semaine", "tranche"])


def add_gap(flow: pd.DataFrame, profile: pd.DataFrame) -> pd.DataFrame:
    """flow + profile -> flow with two new columns: `reference` and `ecart` (the gap).
    Slots whose reference is 0 get a gap of 0 (a gap relative to nothing means nothing)."""
    out = attach_reference(flow, profile)
    ref = out["reference"]
    out["ecart"] = relative_gap(ref, out["debit"]).where(ref > 0, 0.0)
    return out