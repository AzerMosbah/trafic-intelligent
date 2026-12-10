"""Aggregation: `passages` -> measured flow per 5-minute window -> gap -> alert.

Windows are *tumbling* (00-05, 05-10, 10-15 ...), aligned on the wall clock. A window is:

  ok                  at least one video run covers it
  donnees_manquantes  no run covers it (camera off, file gap, crash) -> never an alert

Flow is counted from the passages table, so the same code works for a replayed CSV and for a
real camera.
"""
from typing import Optional

import pandas as pd
from sqlalchemy import delete
from sqlalchemy.engine import Engine

from src.anomaly.detector import Params, run_detector
from src.anomaly.gap import add_gap, calibration_factor
from src.db.models import alertes, video_runs
from src.db.store import (load_flux, load_passages, save_alert, save_detector_state,
                          upsert_flux)

WINDOW = pd.Timedelta(minutes=5)


def _coverage(engine: Engine, camera_id: int) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """[start, end) intervals covered by a video run of that camera."""
    df = pd.read_sql(
        video_runs.select().where(video_runs.c.camera_id == int(camera_id)), engine)
    out = []
    for _, row in df.iterrows():
        start = pd.Timestamp(row["started_at"])
        end = pd.Timestamp(row["finished_at"]) if pd.notna(row["finished_at"]) else None
        if end is not None:
            out.append((start, end))
    return out


def _coverage_ratio(ts_start, ts_end, coverage) -> float:
    """Fraction of [ts_start, ts_end) covered by at least one video run (0..1)."""
    total = (ts_end - ts_start).total_seconds()
    if total <= 0:
        return 0.0
    covered = 0.0
    for start, end in coverage:
        lo = max(start, ts_start)
        hi = min(end, ts_end)
        if hi > lo:
            covered += (hi - lo).total_seconds()
    return min(1.0, covered / total)


def flow_windows(engine: Engine, camera_id: int, start, end,
                 window: pd.Timedelta = WINDOW) -> pd.DataFrame:
    """Measured flow for every window of [start, end). Missing windows are kept with status."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    passages = load_passages(engine, camera_id, start, end)
    coverage = _coverage(engine, camera_id)

    if not passages.empty:
        passages["fenetre"] = passages["horodatage"].dt.floor(window)
        counts = passages.groupby("fenetre").size()
    else:
        counts = pd.Series(dtype="int64")

    rows = []
    for ts in pd.date_range(start, end, freq=window, inclusive="left"):
        ts_end = ts + window
        debit = int(counts.get(ts, 0))
        ratio = 1.0 if not coverage else _coverage_ratio(ts, ts_end, coverage)
        if ratio >= 0.98:
            statut = "ok"
        elif ratio <= 0.0:
            statut = "donnees_manquantes"
        else:
            statut = "partielle"       # half a window is not a 50 % drop: it is unusable
        rows.append({"time": ts, "fenetre_fin": ts_end, "debit": debit,
                     "nb_passages": debit, "statut": statut})
    return pd.DataFrame(rows)


def build_flow(engine: Engine, camera_id: int, profile: pd.DataFrame,
               calibration: Optional[float] = None, start=None, end=None,
               persist: bool = True) -> pd.DataFrame:
    """Aggregate passages, attach the (calibrated) reference and the gap, store the windows."""
    if start is None or end is None:
        df = pd.read_sql(
            video_runs.select().where(video_runs.c.camera_id == int(camera_id)), engine)
        if df.empty:
            raise ValueError("no video run for this camera: ingest a video first")
        start = pd.Timestamp(df["started_at"].min())
        ends = [pd.Timestamp(x) for x in df["finished_at"].dropna()]
        end = max(ends) if ends else pd.Timestamp(df["started_at"].max()) + WINDOW

    flow = flow_windows(engine, camera_id, start, end)

    if calibration is None:
        positives = flow[flow["statut"] == "ok"]
        if positives.empty:
            raise ValueError("no usable window for calibration")
        calibration = calibration_factor(positives, profile)

    flow = add_gap(flow, profile, calibration=calibration or 1.0)
    flow.loc[flow["statut"] != "ok", "ecart"] = None

    if persist:
        upsert_flux(engine, camera_id, [{
            "fenetre_debut": r.time, "fenetre_fin": r.fenetre_fin, "debit": r.debit,
            "reference": r.reference, "ecart": r.ecart, "statut": r.statut,
        } for r in flow.itertuples(index=False)])
    return flow


def detect_camera(engine: Engine, camera_id: int, params: Params, reset: bool = True) -> list[dict]:
    """Run the detector over the stored windows and persist the alerts."""
    if reset:
        # Clear the pointer first: `detector_state.active_alert_id` references `alertes` and the
        # delete would fail on PostgreSQL with a foreign-key violation.
        save_detector_state(engine, camera_id, {
            "last_window_end": None, "consecutive": 0, "first_suspect": None,
            "run_max_gap": 0.0, "calm": 0, "active_alert_id": None,
        })
        with engine.begin() as conn:
            conn.execute(delete(alertes).where(alertes.c.camera_id == int(camera_id)))

    flux = load_flux(engine, camera_id)
    if flux.empty:
        return []
    flux = flux.rename(columns={"fenetre_debut": "time"})
    alerts = run_detector(flux, params)

    out = []
    for alert in alerts:
        alert_id = save_alert(engine, camera_id, alert)
        out.append({
            "id": alert_id, "debut": alert.start, "detectee_le": alert.detected_at,
            "fin": alert.end, "ecart_max": round(alert.max_gap, 3),
            "niveau": alert.niveau, "latence_min": round((alert.latence_s or 0) / 60, 2),
        })
    save_detector_state(engine, camera_id, {
        "last_window_end": pd.Timestamp(flux["time"].max()) + WINDOW,
        "consecutive": 0, "first_suspect": None, "run_max_gap": 0.0, "calm": 0,
        "active_alert_id": None,
    })
    return out
