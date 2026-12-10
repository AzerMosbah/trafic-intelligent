"""Persistence layer for cameras, reference profiles, and alerts."""
from datetime import datetime, time
from typing import Optional

import pandas as pd
from sqlalchemy import delete, select, update
from sqlalchemy.engine import Engine

from src.anomaly.detector import Alert
from src.db.models import alertes, cameras, profil_reference


def _to_py_datetime(val: Optional[datetime | pd.Timestamp]) -> Optional[datetime]:
    """Convert pandas Timestamp to a plain Python datetime (or None)."""
    if val is None or pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime()
    return val


def ensure_camera(
    engine: Engine,
    camera_id: int,
    nom: str,
    troncon: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> None:
    """Inserts the camera if it doesn't exist yet."""
    cam_id = int(camera_id)
    with engine.begin() as conn:
        exists = conn.execute(
            select(cameras.c.id).where(cameras.c.id == cam_id)
        ).first()
        if exists is None:
            conn.execute(
                cameras.insert().values(
                    id=cam_id,
                    nom=str(nom),
                    troncon=str(troncon) if troncon is not None else None,
                    latitude=float(latitude) if latitude is not None else None,
                    longitude=float(longitude) if longitude is not None else None,
                )
            )


def save_profile(
    engine: Engine,
    camera_id: int,
    profile: pd.DataFrame,
    updated_at: Optional[datetime | pd.Timestamp] = None,
) -> None:
    """Stores the DataFrame returned by build_profile in profil_reference.

    Saving again replaces the old profile (never duplicates).
    """
    cam_id = int(camera_id)
    ts_updated = _to_py_datetime(updated_at) or datetime.now()

    rows = []
    for (jour_semaine, tranche), row in profile.iterrows():
        slot = tranche if isinstance(tranche, time) else time.fromisoformat(str(tranche))
        rows.append(
            {
                "camera_id": cam_id,
                "jour_semaine": int(jour_semaine),
                "tranche_horaire": slot,
                "debit_moyen": float(row["debit_moyen"]),
                "ecart_type": float(row["ecart_type"]),
                "nb_echantillons": int(row["nb_echantillons"]),
                "mis_a_jour_le": ts_updated,
            }
        )

    with engine.begin() as conn:
        conn.execute(
            delete(profil_reference).where(profil_reference.c.camera_id == cam_id)
        )
        if rows:
            conn.execute(profil_reference.insert(), rows)


def load_profile(engine: Engine, camera_id: int) -> pd.DataFrame:
    """Returns a DataFrame identical to what build_profile produced:

    Index: (jour_semaine, tranche)
    Columns: debit_moyen, ecart_type, nb_echantillons
    """
    cam_id = int(camera_id)
    stmt = (
        select(
            profil_reference.c.jour_semaine,
            profil_reference.c.tranche_horaire.label("tranche"),
            profil_reference.c.debit_moyen,
            profil_reference.c.ecart_type,
            profil_reference.c.nb_echantillons,
        )
        .where(profil_reference.c.camera_id == cam_id)
        .order_by(profil_reference.c.jour_semaine, profil_reference.c.tranche_horaire)
    )

    df = pd.read_sql(stmt, engine)

    if df.empty:
        return pd.DataFrame(
            columns=["debit_moyen", "ecart_type", "nb_echantillons"],
            index=pd.MultiIndex.from_tuples([], names=["jour_semaine", "tranche"]),
        )

    # Ensure Python datetime.time objects (SQLite drivers sometimes return strings)
    df["tranche"] = df["tranche"].apply(
        lambda t: t if isinstance(t, time) else time.fromisoformat(str(t))
    )
    df["jour_semaine"] = df["jour_semaine"].astype("int64")
    df["debit_moyen"] = df["debit_moyen"].astype("float64")
    df["ecart_type"] = df["ecart_type"].astype("float64")
    df["nb_echantillons"] = df["nb_echantillons"].astype("int64")

    return df.set_index(["jour_semaine", "tranche"])


def save_alert(engine: Engine, camera_id: int, alert: Alert) -> int:
    """Stores a detector Alert and returns the new id.

    Status is 'active' if end is None, otherwise 'resolue'.
    """
    end_dt = _to_py_datetime(alert.end)
    statut = "active" if end_dt is None else "resolue"

    stmt = (
        alertes.insert()
        .values(
            camera_id=int(camera_id),
            debut=_to_py_datetime(alert.start),
            detectee_le=_to_py_datetime(alert.detected_at),
            fin=end_dt,
            ecart_max=float(alert.max_gap),
            statut=statut,
        )
        .returning(alertes.c.id)
    )

    with engine.begin() as conn:
        result = conn.execute(stmt)
        return int(result.scalar_one())


def close_alert(engine: Engine, alert_id: int, end: datetime | pd.Timestamp) -> None:
    """Sets the end time and the status 'resolue'."""
    stmt = (
        update(alertes)
        .where(alertes.c.id == int(alert_id))
        .values(fin=_to_py_datetime(end), statut="resolue")
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def list_alerts(engine: Engine, camera_id: Optional[int] = None) -> pd.DataFrame:
    """Returns the alerts as a DataFrame, oldest first."""
    stmt = select(alertes).order_by(alertes.c.debut.asc(), alertes.c.id.asc())
    if camera_id is not None:
        stmt = stmt.where(alertes.c.camera_id == int(camera_id))

    return pd.read_sql(stmt, engine)