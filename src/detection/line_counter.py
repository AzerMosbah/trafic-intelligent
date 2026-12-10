"""Virtual counting line.

A vehicle is counted when the segment between its previous and its current centre crosses the
line, not when it is *near* the line. The first version used `abs(cy - LINE_Y) < 12`, which
counts a vehicle that stops on the line, counts it twice if it moves back and forth, and can
miss a fast one between two frames.

Each track is counted at most once, and the direction of the crossing is kept.
"""
from typing import Optional

Point = tuple[float, float]


def segments_intersect(p1: Point, p2: Point, p3: Point, p4: Point) -> bool:
    """True when segment p1-p2 crosses segment p3-p4 (proper crossing)."""
    def orient(a: Point, b: Point, c: Point) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    d1 = orient(p3, p4, p1)
    d2 = orient(p3, p4, p2)
    d3 = orient(p1, p2, p3)
    d4 = orient(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


class LineCounter:
    def __init__(self, line, width: int, height: int, direction: str = "both",
                 min_move: float = 2.0):
        """line: two normalized points [[x1, y1], [x2, y2]] in a 0-1 frame."""
        (x1, y1), (x2, y2) = line
        self.p1 = (float(x1) * width, float(y1) * height)
        self.p2 = (float(x2) * width, float(y2) * height)
        self.direction = direction
        self.min_move = float(min_move)
        self._prev: dict[int, Point] = {}
        self._counted: set[int] = set()

    def update(self, track_id: int, centre: Point) -> Optional[str]:
        """Feed one track position. Returns 'descendante', 'montante' or None."""
        prev = self._prev.get(track_id)
        self._prev[track_id] = centre
        if prev is None or track_id in self._counted:
            return None

        dx = centre[0] - prev[0]
        dy = centre[1] - prev[1]
        if (dx * dx + dy * dy) ** 0.5 < self.min_move:
            return None

        if not segments_intersect(prev, centre, self.p1, self.p2):
            return None

        direction = "descendante" if dy >= 0 else "montante"
        if self.direction not in ("both", direction):
            return None

        self._counted.add(track_id)
        return direction

    def forget(self, track_id: int) -> None:
        self._prev.pop(track_id, None)
