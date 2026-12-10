"""Database model: the single source of truth for every table.

Defined with SQLAlchemy so the same code works on PostgreSQL (target) and SQLite (local
fallback for quick tests).  `src/db/schema.sql` no longer exists on purpose: the tables are
created from this file by `trafic init-db`, so the schema can never drift again.

Tables:
  cameras           one row per camera, with the location used by the alerts
  video_runs        one row per processed video: heartbeat, so a missing window can be told
                    apart from a camera that was simply not running
  passages          one row per vehicle crossing the counting line
  profil_reference  normal flow per camera, weekday and 5-minute slot
  calibrations      scale factor between the (synthetic) profile and the real camera flow
  flux_fenetre      aggregated flow per 5-minute window, with its reference and gap
  alertes           detected incidents
  detector_state    detector memory, so a restart does not lose a running alert
"""
from sqlalchemy import (CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer,
                        MetaData, SmallInteger, String, Table, Time, UniqueConstraint)

metadata = MetaData()

cameras = Table(
    "cameras", metadata,
    Column("id", Integer, primary_key=True),
    Column("nom", String(100), nullable=False),
    Column("troncon", String(200)),
    Column("latitude", Float),
    Column("longitude", Float),
    Column("actif", Integer, nullable=False, server_default="1"),
)

# One row per processed video (or live session): proof the camera was running.
video_runs = Table(
    "video_runs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("video_path", String(500), nullable=False),
    Column("started_at", DateTime, nullable=False),      # virtual time of the first frame
    Column("finished_at", DateTime),
    Column("frames_total", Integer),
    Column("frames_processed", Integer),
    Column("sample_fps", Float),
    Column("status", String(20), nullable=False, server_default="running"),
    CheckConstraint("status IN ('running','done','failed')", name="ck_video_runs_status"),
)

passages = Table(
    "passages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("run_id", Integer, ForeignKey("video_runs.id")),
    Column("horodatage", DateTime, nullable=False),          # UTC
    Column("type_vehicule", String(20), nullable=False),
    Column("score_confiance", Float),
    Column("track_id", Integer),
    Column("frame_idx", Integer),
    Column("direction", String(12)),                 # "descendante" = 11 characters
    CheckConstraint("score_confiance BETWEEN 0 AND 1", name="ck_passages_score"),
    UniqueConstraint("run_id", "track_id", name="uq_passages_run_track"),
    Index("idx_passages_cam_time", "camera_id", "horodatage"),
)

profil_reference = Table(
    "profil_reference", metadata,
    Column("camera_id", Integer, ForeignKey("cameras.id"), primary_key=True),
    Column("jour_semaine", SmallInteger, primary_key=True),      # 1 = Monday ... 7 = Sunday
    Column("tranche_horaire", Time, primary_key=True),           # start of the 5-minute slot
    Column("debit_moyen", Float, nullable=False),
    Column("ecart_type", Float),                                 # NULL when only one sample
    Column("nb_echantillons", Integer, nullable=False),
    Column("mis_a_jour_le", DateTime, nullable=False),
    CheckConstraint("jour_semaine BETWEEN 1 AND 7", name="ck_profil_jour"),
)

calibrations = Table(
    "calibrations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("facteur", Float, nullable=False),                    # real flow / synthetic flow
    Column("debut", DateTime, nullable=False),
    Column("fin", DateTime, nullable=False),
    Column("methode", String(50)),
    Column("calibre_le", DateTime, nullable=False),
)

flux_fenetre = Table(
    "flux_fenetre", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("fenetre_debut", DateTime, nullable=False),
    Column("fenetre_fin", DateTime, nullable=False),
    Column("debit", Integer),
    Column("reference", Float),
    Column("ecart", Float),
    Column("statut", String(25), nullable=False, server_default="ok"),
    UniqueConstraint("camera_id", "fenetre_debut", name="uq_flux_cam_debut"),
    CheckConstraint("statut IN ('ok','partielle','donnees_manquantes','panne','profil_indisponible')",
                    name="ck_flux_statut"),
)

alertes = Table(
    "alertes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("debut", DateTime, nullable=False),                   # start of the first suspicious window
    Column("detectee_le", DateTime, nullable=False),             # END of the window that raised it
    Column("fin", DateTime),                                     # NULL while ongoing
    Column("ecart_max", Float, nullable=False),
    Column("reference", Float),
    Column("mesure", Float),
    Column("latence_s", Float),
    Column("niveau", String(16), nullable=False, server_default="suspect"),
    Column("statut", String(30), nullable=False, server_default="active"),
    CheckConstraint(
        "statut IN ('active','resolue','faux_positif_confirme','donnees_indisponibles')",
        name="ck_alertes_statut"),
    CheckConstraint("niveau IN ('suspect','confirme')", name="ck_alertes_niveau"),
)

detector_state = Table(
    "detector_state", metadata,
    Column("camera_id", Integer, ForeignKey("cameras.id"), primary_key=True),
    Column("last_window_end", DateTime),
    Column("consecutive", Integer, nullable=False, server_default="0"),
    Column("first_suspect", DateTime),
    Column("run_max_gap", Float, nullable=False, server_default="0"),
    Column("calm", Integer, nullable=False, server_default="0"),
    Column("active_alert_id", Integer, ForeignKey("alertes.id")),
)
