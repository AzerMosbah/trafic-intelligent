"""Alert rule: relative gap + temporal confirmation (BF-6, BNF-2).

    ALERT starts   when the gap is above `threshold` for `n` consecutive windows
    ALERT resolves when the gap is below `resolve_threshold` for `m` consecutive windows

Time semantics (important):
    `start`       = beginning of the first suspicious window
    `detected_at` = END of the window that raised the alert = the moment the data is available
    `latence_s`   = detected_at - start

That is what makes the 5-minute objective measurable: with `n=1` the latency is exactly one
window (5 min), with `n=2` it is 10 min.

Windows with missing data (`statut != "ok"`), no reference (`reference is None`) or too few
vehicles (`reference < min_reference`) are *unknown*: they never raise an alert and they never
resolve one, so a camera outage cannot be mistaken for a traffic jam.
"""
from dataclasses import dataclass
from typing import Optional

import pandas as pd

WINDOW = pd.Timedelta(minutes=5)


@dataclass
class Params:
    threshold: float = 0.30           # gap above which a window is suspicious
    n: int = 1                        # consecutive suspicious windows needed to raise the alert
    resolve_threshold: float = 0.15   # gap below which a window is "back to normal"
    m: int = 2                        # consecutive calm windows needed to end the alert
    min_reference: float = 50.0       # ignore windows where normal flow is too low to be meaningful

    def validate(self) -> None:
        if self.n < 1:
            raise ValueError("n must be >= 1")
        if self.m < 1:
            raise ValueError("m must be >= 1")
        if not 0 < self.threshold <= 1:
            raise ValueError("threshold must be in (0, 1]")
        if not 0 <= self.resolve_threshold <= self.threshold:
            raise ValueError("0 <= resolve_threshold <= threshold is required")


# Tuned on the real 15-minute video (traffic stable within +-5 %) and on the synthetic week.
FAST = Params(threshold=0.30, n=1)        # alert at 5 min, confirmation at 10 min
CONFIRMED = Params(threshold=0.30, n=2)   # alert at 10 min, no suspect stage
TUNED = FAST                              # kept for the notebooks


@dataclass
class Alert:
    start: pd.Timestamp
    detected_at: Optional[pd.Timestamp] = None
    end: Optional[pd.Timestamp] = None
    max_gap: float = 0.0
    reference: Optional[float] = None
    measured: Optional[float] = None
    niveau: str = "suspect"                 # "suspect" or "confirme"

    @property
    def latence_s(self) -> Optional[float]:
        if self.detected_at is None:
            return None
        return (self.detected_at - self.start).total_seconds()


class AnomalyDetector:
    def __init__(self, params: Params = FAST):
        params.validate()
        self.p = params
        self.alerts: list[Alert] = []
        self.active: Optional[Alert] = None
        self._consecutive = 0
        self._first_suspect: Optional[pd.Timestamp] = None
        self._run_max_gap = 0.0
        self._calm = 0

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        return {
            "consecutive": self._consecutive,
            "first_suspect": self._first_suspect,
            "run_max_gap": self._run_max_gap,
            "calm": self._calm,
            "active_alert_id": getattr(self, "active_alert_id", None),
        }

    # ------------------------------------------------------------------ update
    def update(self, time: pd.Timestamp, gap: Optional[float],
               reference: Optional[float] = None, statut: str = "ok",
               window_end: Optional[pd.Timestamp] = None,
               measured: Optional[float] = None) -> Optional[str]:
        """Process one window. Returns "ALERT", "CONFIRM", "RESOLVED" or None."""
        end = window_end if window_end is not None else time + WINDOW

        unknown = (
            gap is None or pd.isna(gap) or statut != "ok"
            or (reference is not None and reference < self.p.min_reference)
        )
        if unknown:
            # A camera outage is not a traffic jam: freeze the state, never resolve.
            return None

        gap = float(gap)

        if self.active is None:
            if gap > self.p.threshold:
                if self._consecutive == 0:
                    self._first_suspect = time
                    self._run_max_gap = gap
                self._consecutive += 1
                self._run_max_gap = max(self._run_max_gap, gap)
                if self._consecutive >= self.p.n:
                    self.active = Alert(
                        start=self._first_suspect, detected_at=end,
                        max_gap=self._run_max_gap, reference=reference, measured=measured,
                        niveau="confirme" if self.p.n >= 2 else "suspect",
                    )
                    self.alerts.append(self.active)
                    self._consecutive = 0
                    self._calm = 0
                    return "ALERT"
            else:
                self._consecutive = 0
            return None

        # An alert is ongoing
        self.active.max_gap = max(self.active.max_gap, gap)
        if gap > self.p.threshold:
            self._calm = 0
            if self.active.niveau == "suspect":
                self.active.niveau = "confirme"
                return "CONFIRM"
            return None

        if gap < self.p.resolve_threshold:
            self._calm += 1
            if self._calm >= self.p.m:
                self.active.end = end
                self.active = None
                self._calm = 0
                return "RESOLVED"
        else:
            self._calm = 0
        return None


def run_detector(df: pd.DataFrame, params: Params = FAST,
                 window: pd.Timedelta = WINDOW) -> list[Alert]:
    """Run the detector over a table with columns `time` and `ecart`.

    Optional columns: `reference`, `statut`, `debit`.
    """
    detector = AnomalyDetector(params)
    for row in df.itertuples(index=False):
        detector.update(
            time=row.time,
            gap=getattr(row, "ecart", None),
            reference=getattr(row, "reference", None),
            statut=getattr(row, "statut", "ok"),
            window_end=row.time + window,
            measured=getattr(row, "debit", None),
        )
    return detector.alerts
