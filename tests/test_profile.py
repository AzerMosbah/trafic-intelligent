"""Tests for the reference profile. Run with:  pytest -q"""
from datetime import time

import pandas as pd
import pytest

from src.profile.build_profile import build_profile


def make_history(days, flow_for_day):
    """Fake history: starts on a Monday, flow = flow_for_day(day_index) in every window."""
    times = pd.date_range("2026-09-14", periods=days * 288, freq="5min")
    day_index = (times - times[0]).days
    return pd.DataFrame({"time": times, "debit": [flow_for_day(d) for d in day_index]})


def test_profile_has_one_row_per_weekday_and_slot():
    p = build_profile(make_history(42, lambda d: 100), weeks=6)
    assert len(p) == 7 * 288


def test_constant_flow_gives_exact_mean_and_zero_spread():
    p = build_profile(make_history(42, lambda d: 100), weeks=6)
    row = p.loc[(1, time(8, 0))]
    assert row["debit_moyen"] == 100
    assert row["ecart_type"] == 0


def test_samples_per_slot_equals_number_of_weeks():
    h = make_history(56, lambda d: 100)
    assert (build_profile(h, weeks=4)["nb_echantillons"] == 4).all()
    assert (build_profile(h, weeks=6)["nb_echantillons"] == 6).all()


def test_sliding_window_ignores_old_weeks():
    # first 4 weeks: flow 100, last 4 weeks: flow 50. A 4-week window must only see the 50s.
    h = make_history(56, lambda d: 100 if d < 28 else 50)
    p = build_profile(h, weeks=4)
    assert p.loc[(1, time(8, 0)), "debit_moyen"] == 50


def test_too_little_history_is_refused():
    with pytest.raises(ValueError):
        build_profile(make_history(20, lambda d: 100), weeks=4)