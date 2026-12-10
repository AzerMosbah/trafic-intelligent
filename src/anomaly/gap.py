"""Gap between the measured flow and the reference profile (BF-5).

    gap = (reference - measured) / reference

    0     -> exactly normal
    0.20  -> 20 % below normal
    0.85  -> 85 % below normal
    < 0   -> busier than normal

Two rules that the first version got wrong:

  * A missing reference is NOT a gap of zero. It means "we do not know", so the gap is NaN
    and the detector ignores the window. Silently pretending that an unknown slot is normal
    hides exactly the incidents we are looking for (new camera, unaligned timestamp, night
    slot missing from the profile).
  * The timestamp is floored to the 5-minute slot before the lookup, so a flow measured at
    14:02 still matches the 14:00 reference instead of finding nothing.

`calibration` is the real/synthetic scale factor of the camera. Without it, a real camera
that sees 350 vehicles per window compared to a synthetic profile of 130 would look like a
permanent +170 % anomaly.
"""
from typing import Optional

import numpy as np
import pandas as pd

WINDOW = pd.Timedelta(minutes=5)


def relative_gap(reference, measured):
    """The formula. Works on numbers, Series or arrays; NaN in, NaN out."""
    ref = pd.to_numeric(pd.Series(reference), errors="coerce") if not np.isscalar(reference) else reference
    return (ref - measured) / ref


def slot_start(times: pd.Series) -> pd.Series:
    """Floor timestamps to the beginning of their 5-minute slot (14:02 -> 14:00)."""
    return times.dt.floor(WINDOW)


def attach_reference(flow: pd.DataFrame, profile: pd.DataFrame,
                     calibration: float = 1.0) -> pd.DataFrame:
    """Add a `reference` column: normal flow for the weekday and slot of each row."""
    out = flow.copy()
    out["_slot"] = slot_start(out["time"])
    out["jour_semaine"] = out["_slot"].dt.day_of_week + 1
    out["tranche"] = out["_slot"].dt.time
    out = out.join(profile[["debit_moyen"]], on=["jour_semaine", "tranche"])
    ref = out["debit_moyen"] * float(calibration)
    out["reference"] = ref.where(ref > 0)
    return out.drop(columns=["jour_semaine", "tranche", "_slot", "debit_moyen"])


def add_gap(flow: pd.DataFrame, profile: pd.DataFrame, calibration: float = 1.0) -> pd.DataFrame:
    """flow + profile -> flow with `reference` and `ecart` columns.

    `ecart` is NaN when the reference is unknown; it is never silently 0.
    """
    out = attach_reference(flow, profile, calibration=calibration)
    ref = out["reference"]
    out["ecart"] = (ref - out["debit"]) / ref
    return out


def calibration_factor(flow: pd.DataFrame, profile: pd.DataFrame,
                       min_reference: float = 1.0) -> Optional[float]:
    """Scale factor = mean real flow / mean synthetic reference, on normal windows only.

    Returns None when no window has a usable reference.
    """
    joined = attach_reference(flow, profile, calibration=1.0)
    usable = joined.dropna(subset=["reference"])
    usable = usable[usable["reference"] >= min_reference]
    if usable.empty:
        return None
    denom = usable["reference"].mean()
    if not denom or np.isnan(denom):
        return None
    return float(usable["debit"].mean() / denom)
