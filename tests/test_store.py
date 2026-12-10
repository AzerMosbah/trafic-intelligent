"""Tests for src/db/store.py using an in-memory SQLite database."""
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from sqlalchemy import create_engine, func, select

from src.anomaly.detector import Alert
from src.db.database import init_db
from src.db.models import profil_reference
from src.db.store import (
    close_alert,
    ensure_camera,
    list_alerts,
    load_profile,
    save_alert,
    save_profile,
)
from src.profile.build_profile import build_profile
from src.synthetic.generate_history import generate_flow


@pytest.fixture
def engine():
    eng = create_engine("sqlite://")
    init_db(eng)
    ensure_camera(eng, 1, "Camera 1")
    return eng


def test_profile_round_trip(engine):
    history = generate_flow("2026-09-14", days=42)
    expected = build_profile(history)

    save_profile(engine, 1, expected)
    loaded = load_profile(engine, 1)

    assert_frame_equal(loaded, expected, check_index_type=False)


def test_save_profile_replaces_existing(engine):
    history = generate_flow("2026-09-14", days=42)
    profile = build_profile(history)

    save_profile(engine, 1, profile)
    save_profile(engine, 1, profile)

    with engine.connect() as conn:
        count = conn.execute(
            select(func.count())
            .select_from(profil_reference)
            .where(profil_reference.c.camera_id == 1)
        ).scalar_one()

    assert count == 2016


def test_alert_lifecycle(engine):
    start_ts = pd.Timestamp("2026-10-01 08:15:00")
    detected_ts = pd.Timestamp("2026-10-01 08:20:00")
    end_ts = pd.Timestamp("2026-10-01 09:05:00")

    alert = Alert(
        start=start_ts,
        detected_at=detected_ts,
        end=None,
        max_gap=0.45,
    )

    alert_id = save_alert(engine, 1, alert)
    assert isinstance(alert_id, int)

    active_df = list_alerts(engine, camera_id=1)
    assert len(active_df) == 1
    assert active_df.loc[0, "id"] == alert_id
    assert active_df.loc[0, "statut"] == "active"
    assert pd.isna(active_df.loc[0, "fin"])

    close_alert(engine, alert_id, end_ts)

    closed_df = list_alerts(engine, camera_id=1)
    assert len(closed_df) == 1
    assert closed_df.loc[0, "statut"] == "resolue"
    assert pd.Timestamp(closed_df.loc[0, "fin"]) == end_ts