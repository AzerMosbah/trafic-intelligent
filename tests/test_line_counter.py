"""Tests for the virtual counting line."""
from src.detection.line_counter import LineCounter, segments_intersect


def test_segments_intersect_basic():
    assert segments_intersect((0, 0), (10, 10), (0, 10), (10, 0))
    assert not segments_intersect((0, 0), (5, 0), (0, 10), (10, 10))


def test_a_vehicle_is_counted_once_when_it_crosses():
    counter = LineCounter([[0.0, 0.5], [1.0, 0.5]], width=100, height=100)
    assert counter.update(1, (50, 40)) is None
    assert counter.update(1, (50, 60)) == "descendante"
    assert counter.update(1, (50, 40)) is None       # already counted


def test_a_vehicle_that_stops_on_the_line_is_not_counted():
    counter = LineCounter([[0.0, 0.5], [1.0, 0.5]], width=100, height=100)
    counter.update(7, (50, 50))
    assert counter.update(7, (50, 50)) is None


def test_direction_filter():
    up = LineCounter([[0.0, 0.5], [1.0, 0.5]], 100, 100, direction="montante")
    up.update(1, (50, 60))
    assert up.update(1, (50, 40)) == "montante"      # crosses upward

    down = LineCounter([[0.0, 0.5], [1.0, 0.5]], 100, 100, direction="descendante")
    down.update(1, (50, 60))
    assert down.update(1, (50, 40)) is None


def test_no_count_without_crossing():
    counter = LineCounter([[0.0, 0.5], [1.0, 0.5]], width=100, height=100)
    counter.update(3, (10, 10))
    assert counter.update(3, (90, 10)) is None
