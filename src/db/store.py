"""Persistence layer: cameras, runs, passages, profiles, calibration, flow windows, alerts."""
from datetime import datetime, time, timezone
from typing import Iterable, Optional

import pandas as pd
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine

from src.anomaly.detector import Alert
from src.db.models import (alertes, calibrations, cameras, detector_state, flux_fenetre,
                           passages, profil_reference, video_runs)


def _dt(val: Optional[datetime | pd.Timestamp]) -> Optional[datetime]:
    """Convert pandas Timestamp to a plain Python datetime (or None)."""
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime()
    return val


def _num(val) -> Optional[float]:
    """float(value) or None when the value is missing/NaN."""
    if val is None or pd.isna(val):
        return None
    return float(val)


# --------------------------------------------------------------------------- cameras

def ensure_camera(engine: Engine, camera_id: int, nom: str, troncon: Optional[str] = None,
                  latitude: Optional[float] = None, longitude: Optional[float] = None) -> None:
    """Insert the camera, or refresh its metadata when it already exists."""
    cam_id = int(camera_id)
    values = {"nom": str(nom)}
    if troncon is not None:
        values["troncon"] = str(troncon)
    if latitude is not None:
        values["latitude"] = float(latitude)
    if longitude is not None:
        values["longitude"] = float(longitude)
    with engine.begin() as conn:
        exists = conn.execute(select(cameras.c.id).where(cameras.c.id == cam_id)).first()
        if exists is None:
            conn.execute(insert(cameras).values(id=cam_id, **values, actif=1))
        else:
            conn.execute(update(cameras).where(cameras.c.id == cam_id).values(**values))


# --------------------------------------------------------------------------- video runs

def create_run(engine: Engine, camera_id: int, video_path: str, started_at, frames_total: int,
               sample_fps: float) -> int:
    with engine.begin() as conn:
        res = conn.execute(
            insert(video_runs).values(
                camera_id=int(camera_id), video_path=str(video_path),
                started_at=_dt(started_at), frames_total=int(frames_total),
                frames_processed=0, sample_fps=float(sample_fps), status="running",
            ).returning(video_runs.c.id)
        )
        return int(res.scalar_one())


def finish_run(engine: Engine, run_id: int, frames_processed: int, status: str = "done",
               finished_at=None) -> None:
    """Close a run. `finished_at` is the VIRTUAL end of the video, not the wall clock: the
    coverage of a run must stay in the same time frame as the passages it produced."""
    with engine.begin() as conn:
        conn.execute(
            update(video_runs).where(video_runs.c.id == int(run_id)).values(
                frames_processed=int(frames_processed),
                finished_at=_dt(finished_at) or datetime.now(timezone.utc).replace(tzinfo=None),
                status=status,
            )
        )


def list_runs(engine: Engine, camera_id: Optional[int] = None) -> pd.DataFrame:
    stmt = select(video_runs).order_by(video_runs.c.started_at)
    if camera_id is not None:
        stmt = stmt.where(video_runs.c.camera_id == int(camera_id))
    return pd.read_sql(stmt, engine)


# --------------------------------------------------------------------------- passages

def insert_passages(engine: Engine, camera_id: int, run_id: int,
                    rows: Iterable[dict]) -> int:
    """Bulk insert vehicle passages. A track is counted once per run (idempotent replay)."""
    rows = list(rows)
    if not rows:
        return 0

    with engine.begin() as conn:
        known = set(
            conn.execute(
                select(passages.c.track_id).where(passages.c.run_id == int(run_id))
            ).scalars()
        )
        payload = []
        for r in rows:
            track_id = r.get("track_id")
            if track_id is not None and int(track_id) in known:
                continue
            payload.append({
                "camera_id": int(camera_id),
                "run_id": int(run_id),
                "horodatage": _dt(r["horodatage"]),
                "type_vehicule": str(r.get("type_vehicule", "voiture")),
                "score_confiance": _num(r.get("score_confiance")),
                "track_id": int(track_id) if track_id is not None else None,
                "frame_idx": int(r["frame_idx"]) if r.get("frame_idx") is not None else None,
                "direction": r.get("direction"),
            })
        if payload:
            conn.execute(insert(passages), payload)
    return len(payload)


def load_passages(engine: Engine, camera_id: int, start=None, end=None) -> pd.DataFrame:
    stmt = select(passages.c.horodatage, passages.c.type_vehicule, passages.c.track_id,
                  passages.c.direction).where(passages.c.camera_id == int(camera_id))
    if start is not None:
        stmt = stmt.where(passages.c.horodatage >= _dt(start))
    if end is not None:
        stmt = stmt.where(passages.c.horodatage < _dt(end))
    df = pd.read_sql(stmt, engine)
    if not df.empty:
        df["horodatage"] = pd.to_datetime(df["horodatage"])
    return df


def count_passages(engine: Engine, camera_id: int, start=None, end=None) -> int:
    stmt = select(func.count()).select_from(passages).where(passages.c.camera_id == int(camera_id))
    if start is not None:
        stmt = stmt.where(passages.c.horodatage >= _dt(start))
    if end is not None:
        stmt = stmt.where(passages.c.horodatage < _dt(end))
    with engine.begin() as conn:
        return int(conn.execute(stmt).scalar_one())


def thin_passages(engine: Engine, camera_id: int, start, end, keep: float) -> int:
    """Keep only a fraction of the passages inside [start, end): used to inject a partial blockage.

    Returns the number of deleted rows.
    """
    import numpy as np

    df = load_passages(engine, camera_id, start, end)
    if df.empty:
        return 0
    rng = np.random.default_rng(0)
    drop_mask = rng.random(len(df)) >= keep
    with engine.begin() as conn:
        ids = conn.execute(
            select(passages.c.id).where(
                passages.c.camera_id == int(camera_id),
                passages.c.horodatage >= _dt(start),
                passages.c.horodatage < _dt(end),
            ).order_by(passages.c.horodatage)
        ).scalars().all()
    ids = list(ids)
    to_delete = [i for i, drop in zip(ids, drop_mask) if drop]
    if to_delete:
        with engine.begin() as conn:
            conn.execute(delete(passages).where(passages.c.id.in_(to_delete)))
    return len(to_delete)


def delete_passages(engine: Engine, camera_id: int, start=None, end=None) -> int:
    stmt = delete(passages).where(passages.c.camera_id == int(camera_id))
    if start is not None:
        stmt = stmt.where(passages.c.horodatage >= _dt(start))
    if end is not None:
        stmt = stmt.where(passages.c.horodatage < _dt(end))
    with engine.begin() as conn:
        return int(conn.execute(stmt).rowcount or 0)


# --------------------------------------------------------------------------- profile

def save_profile(engine: Engine, camera_id: int, profile: pd.DataFrame,
                 updated_at: Optional[datetime | pd.Timestamp] = None) -> None:
    """Store the DataFrame returned by build_profile (replaces the previous profile)."""
    cam_id = int(camera_id)
    ts = _dt(updated_at) or datetime.now(timezone.utc).replace(tzinfo=None)

    rows = []
    for (jour_semaine, tranche), row in profile.iterrows():
        slot = tranche if isinstance(tranche, time) else time.fromisoformat(str(tranche))
        rows.append({
            "camera_id": cam_id,
            "jour_semaine": int(jour_semaine),
            "tranche_horaire": slot,
            "debit_moyen": float(row["debit_moyen"]),
            "ecart_type": _num(row.get("ecart_type")),
            "nb_echantillons": int(row.get("nb_echantillons", 1)),
            "mis_a_jour_le": ts,
        })

    with engine.begin() as conn:
        conn.execute(delete(profil_reference).where(profil_reference.c.camera_id == cam_id))
        if rows:
            conn.execute(insert(profil_reference), rows)


def load_profile(engine: Engine, camera_id: int) -> pd.DataFrame:
    """Return the stored profile indexed by (jour_semaine, tranche)."""
    cam_id = int(camera_id)
    stmt = (
        select(profil_reference.c.jour_semaine,
               profil_reference.c.tranche_horaire.label("tranche"),
               profil_reference.c.debit_moyen,
               profil_reference.c.ecart_type,
               profil_reference.c.nb_echantillons)
        .where(profil_reference.c.camera_id == cam_id)
        .order_by(profil_reference.c.jour_semaine, profil_reference.c.tranche_horaire)
    )
    df = pd.read_sql(stmt, engine)
    if df.empty:
        return pd.DataFrame(
            columns=["debit_moyen", "ecart_type", "nb_echantillons"],
            index=pd.MultiIndex.from_tuples([], names=["jour_semaine", "tranche"]),
        )
    df["tranche"] = df["tranche"].apply(
        lambda t: t if isinstance(t, time) else time.fromisoformat(str(t))
    )
    df["jour_semaine"] = df["jour_semaine"].astype("int64")
    df["debit_moyen"] = df["debit_moyen"].astype("float64")
    df["ecart_type"] = pd.to_numeric(df["ecart_type"], errors="coerce")
    df["nb_echantillons"] = df["nb_echantillons"].astype("int64")
    return df.set_index(["jour_semaine", "tranche"])


# --------------------------------------------------------------------------- calibration

def save_calibration(engine: Engine, camera_id: int, facteur: float, debut, fin,
                     methode: str = "moyenne_fenetre_normale") -> int:
    with engine.begin() as conn:
        res = conn.execute(
            insert(calibrations).values(
                camera_id=int(camera_id), facteur=float(facteur), debut=_dt(debut),
                fin=_dt(fin), methode=methode, calibre_le=datetime.now(timezone.utc).replace(tzinfo=None),
            ).returning(calibrations.c.id)
        )
        return int(res.scalar_one())


def load_calibration(engine: Engine, camera_id: int) -> Optional[float]:
    """Latest calibration factor for the camera, or None when the camera was never calibrated."""
    stmt = (select(calibrations.c.facteur)
            .where(calibrations.c.camera_id == int(camera_id))
            .order_by(calibrations.c.calibre_le.desc())
            .limit(1))
    with engine.begin() as conn:
        val = conn.execute(stmt).scalar_one_or_none()
    return float(val) if val is not None else None


# --------------------------------------------------------------------------- flow windows

def upsert_flux(engine: Engine, camera_id: int, rows: Iterable[dict]) -> int:
    """Replace the flow windows given (one row per window start)."""
    rows = list(rows)
    if not rows:
        return 0
    starts = [r["fenetre_debut"] for r in rows]
    with engine.begin() as conn:
        conn.execute(delete(flux_fenetre).where(
            flux_fenetre.c.camera_id == int(camera_id),
            flux_fenetre.c.fenetre_debut.in_([_dt(s) for s in starts]),
        ))
        conn.execute(insert(flux_fenetre), [
            {
                "camera_id": int(camera_id),
                "fenetre_debut": _dt(r["fenetre_debut"]),
                "fenetre_fin": _dt(r["fenetre_fin"]),
                "debit": int(r["debit"]) if r.get("debit") is not None else None,
                "reference": _num(r.get("reference")),
                "ecart": _num(r.get("ecart")),
                "statut": str(r.get("statut", "ok")),
            } for r in rows
        ])
    return len(rows)


def load_flux(engine: Engine, camera_id: int, start=None, end=None) -> pd.DataFrame:
    stmt = select(flux_fenetre).where(flux_fenetre.c.camera_id == int(camera_id))
    if start is not None:
        stmt = stmt.where(flux_fenetre.c.fenetre_debut >= _dt(start))
    if end is not None:
        stmt = stmt.where(flux_fenetre.c.fenetre_debut < _dt(end))
    stmt = stmt.order_by(flux_fenetre.c.fenetre_debut)
    df = pd.read_sql(stmt, engine)
    if not df.empty:
        for col in ("fenetre_debut", "fenetre_fin"):
            df[col] = pd.to_datetime(df[col])
    return df


# --------------------------------------------------------------------------- alerts

def save_alert(engine: Engine, camera_id: int, alert: Alert) -> int:
    """Store a detector Alert and return its id."""
    end_dt = _dt(alert.end)
    detectee = _dt(alert.detected_at) if alert.detected_at is not None else _dt(alert.start)
    debut = _dt(alert.start)
    latence = (detectee - debut).total_seconds() if detectee and debut else None

    with engine.begin() as conn:
        res = conn.execute(
            insert(alertes).values(
                camera_id=int(camera_id),
                debut=debut,
                detectee_le=detectee,
                fin=end_dt,
                ecart_max=float(alert.max_gap),
                reference=_num(alert.reference),
                mesure=_num(alert.measured),
                latence_s=latence,
                niveau=getattr(alert, "niveau", "suspect"),
                statut="active" if end_dt is None else "resolue",
            ).returning(alertes.c.id)
        )
        return int(res.scalar_one())


def close_alert(engine: Engine, alert_id: int, end, ecart_max: float | None = None) -> None:
    values = {"fin": _dt(end), "statut": "resolue"}
    if ecart_max is not None:
        values["ecart_max"] = float(ecart_max)
    with engine.begin() as conn:
        conn.execute(update(alertes).where(alertes.c.id == int(alert_id)).values(**values))


def list_alerts(engine: Engine, camera_id: Optional[int] = None,
                statut: Optional[str] = None) -> pd.DataFrame:
    """Alerts joined with the camera, so the time AND the place are available."""
    stmt = (
        select(
            alertes.c.id,
            alertes.c.camera_id,
            cameras.c.nom,
            cameras.c.troncon,
            cameras.c.latitude,
            cameras.c.longitude,
            alertes.c.debut,
            alertes.c.detectee_le,
            alertes.c.fin,
            alertes.c.ecart_max,
            alertes.c.reference,
            alertes.c.mesure,
            alertes.c.latence_s,
            alertes.c.niveau,
            alertes.c.statut,
        )
        .select_from(alertes.join(cameras, alertes.c.camera_id == cameras.c.id))
        .order_by(alertes.c.debut.asc(), alertes.c.id.asc())
    )
    if camera_id is not None:
        stmt = stmt.where(alertes.c.camera_id == int(camera_id))
    if statut is not None:
        stmt = stmt.where(alertes.c.statut == statut)
    df = pd.read_sql(stmt, engine)
    if not df.empty:
        for col in ("debut", "detectee_le", "fin"):
            df[col] = pd.to_datetime(df[col])
    return df


def get_alert(engine: Engine, alert_id: int) -> Optional[dict]:
    df = list_alerts(engine)
    if df.empty:
        return None
    row = df[df["id"] == int(alert_id)]
    return None if row.empty else row.iloc[0].to_dict()


# --------------------------------------------------------------------------- detector state

def save_detector_state(engine: Engine, camera_id: int, state: dict) -> None:
    values = {
        "last_window_end": _dt(state.get("last_window_end")),
        "consecutive": int(state.get("consecutive", 0)),
        "first_suspect": _dt(state.get("first_suspect")),
        "run_max_gap": float(state.get("run_max_gap", 0.0)),
        "calm": int(state.get("calm", 0)),
        "active_alert_id": int(state["active_alert_id"]) if state.get("active_alert_id") else None,
    }
    with engine.begin() as conn:
        exists = conn.execute(
            select(detector_state.c.camera_id).where(detector_state.c.camera_id == int(camera_id))
        ).first()
        if exists is None:
            conn.execute(insert(detector_state).values(camera_id=int(camera_id), **values))
        else:
            conn.execute(update(detector_state).where(
                detector_state.c.camera_id == int(camera_id)).values(**values))


def load_detector_state(engine: Engine, camera_id: int) -> Optional[dict]:
    with engine.begin() as conn:
        row = conn.execute(
            select(detector_state).where(detector_state.c.camera_id == int(camera_id))
        ).mappings().first()
    return dict(row) if row else None
