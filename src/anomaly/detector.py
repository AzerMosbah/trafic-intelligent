"""Alert rule: threshold with temporal confirmation (BF-6, BNF-2).

    ALERT starts   when the gap is above `threshold` for `n` windows in a row
    ALERT resolves when the gap is below `resolve_threshold` for `m` windows in a row

Two different thresholds (hysteresis) stop the alert from flickering on and off when the gap
hovers around a single value. Between the two thresholds, an active alert simply stays active.

The detector only receives the gap (see gap.py), one window at a time, like the real system
would as new windows arrive. It has to remember some state between windows.
"""
from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass
class Params:
    threshold: float = 0.60           # gap above which a window is suspicious
    n: int = 3                        # consecutive suspicious windows needed to raise the alert
    resolve_threshold: float = 0.20   # gap below which a window is "back to normal"
    m: int = 3                        # consecutive calm windows needed to end the alert

# Chosen with the parameter study in notebooks/06_evaluation.ipynb: the threshold lies between
# the normal noise (about 0.11) and the gap of a 40% drop (0.31 to 0.47); n=2 is the smallest
# confirmation that protects against a single-window glitch.
TUNED = Params(threshold=0.25, n=2)


@dataclass
class Alert:
    start: pd.Timestamp                  # first suspicious window of the confirmed run
    detected_at: pd.Timestamp            # window where the alert was raised
    end: Optional[pd.Timestamp] = None   # None while the alert is ongoing
    max_gap: float = 0.0                 # worst gap seen during the alert


class AnomalyDetector:
    def __init__(self, params: Params = Params()):
        self.p = params
        self.alerts: list[Alert] = []
        self.active: Optional[Alert] = None
        self._consecutive = 0            # suspicious windows in a row
        self._first_suspect = None       # when that run started
        self._run_max_gap = 0.0          # worst gap of that run
        self._calm = 0                   # calm windows in a row (only while an alert is active)

    def update(self, time: pd.Timestamp, gap: float) -> Optional[str]:
        """Process one window. Returns "ALERT" or "RESOLVED" when something happens, else None."""
        if self.active is None:
            if gap > self.p.threshold:
                if self._consecutive == 0:
                    self._first_suspect = time
                    self._run_max_gap = gap
                self._consecutive += 1
                self._run_max_gap = max(self._run_max_gap, gap)
                if self._consecutive >= self.p.n:
                    self.active = Alert(start=self._first_suspect, detected_at=time,
                                        max_gap=self._run_max_gap)
                    self.alerts.append(self.active)
                    self._consecutive = 0
                    self._calm = 0
                    return "ALERT"
            else:
                self._consecutive = 0        # the run is broken: start counting again
            return None

        # An alert is ongoing
        self.active.max_gap = max(self.active.max_gap, gap)
        if gap < self.p.resolve_threshold:
            self._calm += 1
            if self._calm >= self.p.m:
                self.active.end = time
                self.active = None
                self._calm = 0
                return "RESOLVED"
        else:
            self._calm = 0
        return None


def run_detector(df: pd.DataFrame, params: Params = Params()) -> list[Alert]:
    """Run the detector over a whole table with the columns `time` and `ecart` (the gap)."""
    detector = AnomalyDetector(params)
    for time, gap in zip(df["time"], df["ecart"]):
        detector.update(time, gap)
    return detector.alerts