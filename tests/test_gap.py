"""Tests for the gap. Run with:  pytest -q"""
import pandas as pd

from src.anomaly.gap import add_gap, attach_reference, relative_gap
from src.profile.build_profile import build_profile


def constant_profile(value):
    """A profile where every slot has the normal flow `value` (built from 6 fake weeks)."""
    times = pd.date_range("2026-09-14", periods=42 * 288, freq="5min")
    return build_profile(pd.DataFrame({"time": times, "debit": value}), weeks=6)


def one_day(flow):
    """One test day (a Wednesday) with the same measured flow in every window."""
    times = pd.date_range("2026-10-28", periods=288, freq="5min")
    return pd.DataFrame({"time": times, "debit": flow})


def test_relative_gap_formula():
    assert relative_gap(100, 20) == 0.8
    assert relative_gap(100, 100) == 0
    assert relative_gap(100, 120) == -0.2


def test_reference_is_attached_to_every_row():
    out = attach_reference(one_day(50), constant_profile(100))
    assert out["reference"].notna().all()
    assert (out["reference"] == 100).all()
    assert list(out.columns) == ["time", "debit", "reference"]


def test_add_gap_on_a_drop():
    out = add_gap(one_day(20), constant_profile(100))
    assert (out["ecart"] == 0.8).all()


def test_zero_reference_gives_zero_gap_not_nan():
    out = add_gap(one_day(0), constant_profile(0))
    assert (out["ecart"] == 0).all()