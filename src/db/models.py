"""Database model: the single source of truth for the tables of section 6 of the specification.

Defined with SQLAlchemy so the same code works on PostgreSQL (target) and SQLite (local
fallback for quick tests).

Additions compared with the specification (and why):
  - cameras table: the spec has camera_id foreign keys but no table to point to, and asks for
    geolocated alerts, so coordinates live here.
  - profil_reference primary key (camera_id, jour_semaine, tranche_horaire): the spec gives none.
  - profil_reference.nb_echantillons: how many observations back each value (reliability).
  - profil_reference.mis_a_jour_le: when the profile was last recomputed (BNF-4, traceability).
  - alertes.detectee_le: when the alert was raised. Needed to measure the detection delay (BNF-1).
"""
from sqlalchemy import (CheckConstraint, Column, DateTime, Enum, Float, ForeignKey, Index, Integer,
                        MetaData, SmallInteger, String, Table, Time)

metadata = MetaData()

cameras = Table(
    "cameras", metadata,
    Column("id", Integer, primary_key=True),
    Column("nom", String(100), nullable=False),
    Column("troncon", String(200)),            # road section covered by the camera
    Column("latitude", Float),
    Column("longitude", Float),
)

# 6.1 Every detected vehicle passage
passages = Table(
    "passages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("horodatage", DateTime, nullable=False),
    Column("type_vehicule", Enum("voiture", "camion", name="type_vehicule"), nullable=False),
    Column("score_confiance", Float),
    CheckConstraint("score_confiance BETWEEN 0 AND 1", name="ck_passages_score"),
    Index("idx_passages_cam_time", "camera_id", "horodatage"),
)

# 6.2 Reference profile: normal flow per camera, weekday and 5-minute slot
profil_reference = Table(
    "profil_reference", metadata,
    Column("camera_id", Integer, ForeignKey("cameras.id"), primary_key=True),
    Column("jour_semaine", SmallInteger, primary_key=True),      # 1 = Monday ... 7 = Sunday
    Column("tranche_horaire", Time, primary_key=True),           # start of the 5-minute slot
    Column("debit_moyen", Float, nullable=False),
    Column("ecart_type", Float, nullable=False),
    Column("nb_echantillons", Integer, nullable=False),
    Column("mis_a_jour_le", DateTime, nullable=False),
    CheckConstraint("jour_semaine BETWEEN 1 AND 7", name="ck_profil_jour"),
)

# 6.3 Alerts
alertes = Table(
    "alertes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("camera_id", Integer, ForeignKey("cameras.id"), nullable=False),
    Column("debut", DateTime, nullable=False),                   # first suspicious window
    Column("detectee_le", DateTime),                             # window where it was raised
    Column("fin", DateTime),                                     # NULL while the alert is ongoing
    Column("ecart_max", Float, nullable=False),
    Column("statut", Enum("active", "resolue", "faux_positif_confirme", name="statut_alerte"),
           nullable=False, server_default="active"),
)