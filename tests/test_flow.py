"""Tests for aggregation + detection on the database (SQLite in memory)."""
import pandas as pd
import pytest
from sqlalchemy import create_engine, insert

from src.aggregation.flow import build_flow, detect_camera, flow_windows
from src.anomaly.detector import FAST
from src.db.database import init_db
from src.db.models import video_runs
from src.db.store import (delete_passages, ensure_camera, insert_passages, list_alerts,
                          save_profile)
from src.profile.build_profile import build_profile
from src.synthetic.generate_history import generate_flow

START = pd.Timestamp("2026-12-10 14:00:00")


@pytest.fixture
def engine():
    eng = create_engine("sqlite://")
    init_db(eng)
    ensure_camera(eng, 1, "Cam 1", troncon="Troncon A", latitude=33.7, longitude=-117.8)
    return eng


def add_run(engine, start, minutes, run_id=1):
    with engine.begin() as conn:
        conn.execute(insert(video_runs).values(
            id=run_id, camera_id=1, video_path="test.mp4", started_at=start,
            finished_at=start + pd.Timedelta(minutes=minutes), frames_total=100,
            frames_processed=100, sample_fps=5, status="done"))


def add_passages(engine, times, run_id=1):
    rows = [{"horodatage": t, "type_vehicule": "voiture", "score_confiance": 0.9,
             "track_id": i, "frame_idx": i, "direction": "descendante"}
            for i, t in enumerate(times)]
    return insert_passages(engine, 1, run_id, rows)


def test_windows_are_counted_and_missing_windows_are_flagged(engine):
    add_run(engine, START, minutes=10)
    add_passages(engine, [START + pd.Timedelta(seconds=30)] * 3)

    flow = flow_windows(engine, 1, START, START + pd.Timedelta(minutes=15))
    assert len(flow) == 3
    assert flow.loc[0, "debit"] == 3
    assert flow.loc[0, "statut"] == "ok"
    assert flow.loc[1, "debit"] == 0 and flow.loc[1, "statut"] == "ok"
    # the run stopped after 10 minutes: the third window has no data at all
    assert flow.loc[2, "statut"] == "donnees_manquantes"


def test_passages_are_not_duplicated_on_replay(engine):
    add_run(engine, START, minutes=10)
    add_passages(engine, [START + pd.Timedelta(minutes=1)] * 5)
    add_passages(engine, [START + pd.Timedelta(minutes=1)] * 5)   # same tracks, same run
    flow = flow_windows(engine, 1, START, START + pd.Timedelta(minutes=5))
    assert flow.loc[0, "debit"] == 5


def test_build_flow_uses_the_calibrated_reference(engine):
    add_run(engine, START, minutes=15)
    # 300 vehicles per window on a real camera, profile says 100 -> k = 3
    add_passages(engine, [START + pd.Timedelta(seconds=1)] * 300)
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    profile.loc[:, "debit_moyen"] = 100.0

    flow = build_flow(engine, 1, profile, calibration=3.0)
    first = flow.iloc[0]
    assert first["reference"] == 300
    assert abs(first["ecart"]) < 1e-9


def test_detection_writes_an_alert_with_place_and_latency(engine):
    add_run(engine, START, minutes=15)
    add_passages(engine, [START + pd.Timedelta(seconds=1)] * 300)
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    profile.loc[:, "debit_moyen"] = 300.0
    save_profile(engine, 1, profile)
    build_flow(engine, 1, profile, calibration=1.0)

    # remove almost everything in the second window -> 85 % drop
    delete_passages(engine, 1, START + pd.Timedelta(minutes=5),
                    START + pd.Timedelta(minutes=10))
    build_flow(engine, 1, profile, calibration=1.0)

    alerts = detect_camera(engine, 1, FAST)
    assert len(alerts) == 1
    assert alerts[0]["debut"] == START + pd.Timedelta(minutes=5)
    assert alerts[0]["latence_min"] == 5.0

    df = list_alerts(engine, camera_id=1)
    assert df.loc[0, "troncon"] == "Troncon A"
    assert df.loc[0, "latitude"] == 33.7
    assert df.loc[0, "latence_s"] == 300


def test_a_quiet_road_does_not_raise_an_alert(engine):
    add_run(engine, START, minutes=5)
    add_passages(engine, [START + pd.Timedelta(seconds=1)] * 10)
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    profile.loc[:, "debit_moyen"] = 10.0
    save_profile(engine, 1, profile)
    build_flow(engine, 1, profile, calibration=1.0)
    assert detect_camera(engine, 1, FAST) == []
