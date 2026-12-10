"""Tests for the alert rule. Run with:  pytest -q"""
import pandas as pd

from src.anomaly.detector import AnomalyDetector, Params, run_detector
from src.anomaly.gap import add_gap
from src.profile.build_profile import build_profile
from src.synthetic.generate_history import add_incident, generate_flow

def test_tuned_params_catch_a_partial_blockage():
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    week = generate_flow("2026-10-26", days=7, seed=123)
    week = add_incident(week, "2026-10-28 14:00", "2026-10-28 15:30", drop=0.40)
    df = add_gap(week, profile)
    assert run_detector(df, Params()) == []                  # the default (0.60, n=3) misses it
    alerts = run_detector(df, TUNED)
    assert len(alerts) == 1 and alerts[0].start == pd.Timestamp("2026-10-28 14:00")


def feed(gaps, params=Params()):
    """Feed a list of gaps, one per 5-minute window starting at 14:00. Returns (detector, events)."""
    detector = AnomalyDetector(params)
    t0 = pd.Timestamp("2026-10-28 14:00")
    events = [detector.update(t0 + pd.Timedelta(minutes=5 * i), g) for i, g in enumerate(gaps)]
    return detector, events


def test_no_alert_on_normal_traffic():
    detector, _ = feed([0.0, 0.05, -0.1, 0.02])
    assert detector.alerts == []


def test_alert_after_exactly_n_windows():
    detector, events = feed([0.8, 0.8, 0.8])
    assert events == [None, None, "ALERT"]
    assert len(detector.alerts) == 1


def test_two_suspicious_windows_are_not_enough():
    detector, _ = feed([0.8, 0.8, 0.0, 0.8, 0.8, 0.0])
    assert detector.alerts == []


def test_alert_start_is_the_first_suspicious_window():
    detector, _ = feed([0.0, 0.8, 0.8, 0.8])
    assert detector.alerts[0].start == pd.Timestamp("2026-10-28 14:05")
    assert detector.alerts[0].detected_at == pd.Timestamp("2026-10-28 14:15")


def test_n_equals_1_reacts_to_a_single_glitch():
    detector, _ = feed([0.0, 1.0, 0.0, 0.0, 0.0], Params(n=1))
    assert len(detector.alerts) == 1
    detector3, _ = feed([0.0, 1.0, 0.0, 0.0, 0.0], Params(n=3))
    assert detector3.alerts == []


def test_resolution_needs_m_calm_windows():
    detector, events = feed([0.8, 0.8, 0.8, 0.1, 0.1, 0.1])
    assert events[-1] == "RESOLVED"
    assert detector.alerts[0].end == pd.Timestamp("2026-10-28 14:25")


def test_hysteresis_keeps_the_alert_between_the_two_thresholds():
    # gap 0.4: below the alert threshold but above the resolution threshold -> stays active
    detector, _ = feed([0.8, 0.8, 0.8, 0.4, 0.4, 0.4, 0.4])
    assert detector.alerts[0].end is None


def test_a_non_calm_window_restarts_the_calm_count():
    detector, _ = feed([0.8, 0.8, 0.8, 0.1, 0.1, 0.5, 0.1, 0.1])
    assert detector.alerts[0].end is None


def test_simulated_incident_is_detected_once():
    """End to end: history -> profile -> test week with an incident -> gap -> detector."""
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    week = generate_flow("2026-10-26", days=7, seed=123)
    week = add_incident(week, "2026-10-28 14:00", "2026-10-28 15:30", drop=0.85)
    alerts = run_detector(add_gap(week, profile))
    assert len(alerts) == 1
    assert alerts[0].start == pd.Timestamp("2026-10-28 14:00")
    assert alerts[0].detected_at == pd.Timestamp("2026-10-28 14:10")
    assert alerts[0].end == pd.Timestamp("2026-10-28 15:40")