"""Tests for the alert rule. Run with:  pytest -q"""
import pandas as pd
import pytest

from src.anomaly.detector import CONFIRMED, FAST, AnomalyDetector, Params, run_detector
from src.anomaly.gap import add_gap
from src.profile.build_profile import build_profile
from src.synthetic.generate_history import add_incident, generate_flow

T0 = pd.Timestamp("2026-10-28 14:00")


def feed(gaps, params=FAST, reference=100.0, statut="ok"):
    detector = AnomalyDetector(params)
    events = [detector.update(T0 + pd.Timedelta(minutes=5 * i), g, reference=reference,
                              statut=statut) for i, g in enumerate(gaps)]
    return detector, events


def test_partial_blockage_is_detected_in_five_minutes():
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    week = generate_flow("2026-10-26", days=7, seed=123)
    week = add_incident(week, "2026-10-28 14:00", "2026-10-28 15:30", drop=0.40)
    df = add_gap(week, profile)

    alerts = run_detector(df, FAST)
    assert len(alerts) == 1
    assert alerts[0].start == pd.Timestamp("2026-10-28 14:00")
    assert alerts[0].latence_s == 300      # the alert is raised at the END of the window


def test_confirmation_mode_costs_five_more_minutes():
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    week = generate_flow("2026-10-26", days=7, seed=123)
    week = add_incident(week, "2026-10-28 14:00", "2026-10-28 15:30", drop=0.40)
    alerts = run_detector(add_gap(week, profile), CONFIRMED)
    assert len(alerts) == 1
    assert alerts[0].latence_s == 600
    assert alerts[0].niveau == "confirme"


def test_no_alert_on_normal_traffic():
    detector, _ = feed([0.0, 0.05, -0.1, 0.02])
    assert detector.alerts == []


def test_alert_after_exactly_n_windows():
    detector, events = feed([0.8, 0.8, 0.8], Params(n=3))
    assert events == [None, None, "ALERT"]
    assert detector.alerts[0].detected_at == T0 + pd.Timedelta(minutes=15)


def test_two_suspicious_windows_are_not_enough_with_n3():
    detector, _ = feed([0.8, 0.8, 0.0, 0.8, 0.8, 0.0], Params(n=3))
    assert detector.alerts == []


def test_alert_start_is_the_first_suspicious_window():
    detector, _ = feed([0.0, 0.8, 0.8, 0.8], Params(n=3))
    assert detector.alerts[0].start == T0 + pd.Timedelta(minutes=5)
    assert detector.alerts[0].detected_at == T0 + pd.Timedelta(minutes=20)


def test_n_equals_1_reacts_to_a_single_glitch():
    detector, _ = feed([0.0, 1.0, 0.0, 0.0, 0.0], Params(n=1))
    assert len(detector.alerts) == 1
    detector3, _ = feed([0.0, 1.0, 0.0, 0.0, 0.0], Params(n=3))
    assert detector3.alerts == []


def test_suspect_becomes_confirmed_on_the_next_suspicious_window():
    detector, events = feed([0.8, 0.8, 0.8])
    assert events[0] == "ALERT"
    assert detector.alerts[0].niveau == "confirme"
    assert events[1] == "CONFIRM"


def test_resolution_needs_m_calm_windows():
    detector, events = feed([0.8, 0.8, 0.8, 0.1, 0.1, 0.1], Params(m=3))
    assert events[-1] == "RESOLVED"
    assert detector.alerts[0].end == T0 + pd.Timedelta(minutes=30)


def test_hysteresis_keeps_the_alert_between_the_two_thresholds():
    detector, _ = feed([0.8, 0.8, 0.8, 0.4, 0.4, 0.4, 0.4])
    assert detector.alerts[0].end is None


def test_a_non_calm_window_restarts_the_calm_count():
    detector, _ = feed([0.8, 0.8, 0.8, 0.1, 0.1, 0.5, 0.1, 0.1], Params(m=3))
    assert detector.alerts[0].end is None


def test_missing_data_never_raises_an_alert():
    detector, events = feed([None, None, None])
    assert events == [None, None, None]
    assert detector.alerts == []


def test_missing_data_never_resolves_an_open_alert():
    detector, events = feed([0.9, None, None], Params(m=1))
    assert detector.alerts[0].end is None


def test_a_window_with_status_missing_is_ignored():
    detector, events = feed([0.9, 0.9], statut="donnees_manquantes")
    assert events == [None, None]
    assert detector.alerts == []


def test_quiet_road_is_not_an_incident():
    # 12 vehicles per window: a drop of 4 would be a 33 % gap but the road is too quiet to judge.
    detector, events = feed([0.9, 0.9], reference=12.0)
    assert events == [None, None]


def test_invalid_params_are_refused():
    with pytest.raises(ValueError):
        Params(n=0).validate()
    with pytest.raises(ValueError):
        Params(resolve_threshold=0.9, threshold=0.3).validate()


def test_simulated_incident_is_detected_once():
    """End to end: history -> profile -> test week with an incident -> gap -> detector."""
    profile = build_profile(generate_flow("2026-09-14", days=42), weeks=6)
    week = generate_flow("2026-10-26", days=7, seed=123)
    week = add_incident(week, "2026-10-28 14:00", "2026-10-28 15:30", drop=0.85)
    alerts = run_detector(add_gap(week, profile))
    assert len(alerts) == 1
    assert alerts[0].start == pd.Timestamp("2026-10-28 14:00")
    assert alerts[0].latence_s == 300
