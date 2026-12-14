"""Ball boxes -> named targets A/B (left to right) with nearest-match continuity.

Coordinates are detection-image pixels (u right, v down). A is the leftmost
ball and B the next one to the right when both are visible. When only one ball
is visible it keeps the role of the last known target closest to it, if it is
within the match gate; otherwise the role is reported as not visible.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

ROLES = ("A", "B")


@dataclass(frozen=True)
class Ball:
    u: float
    v: float
    r: float
    score: float

    @classmethod
    def from_box(cls, box):
        x1, y1, x2, y2, score = box
        return cls((x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1) / 2, score)


def assign_left_to_right(balls):
    """Return {role: Ball} for up to two balls ordered by u (A = left)."""
    ordered = sorted(balls, key=lambda ball: ball.u)[: len(ROLES)]
    return dict(zip(ROLES, ordered))


class TargetTracker:
    def __init__(self, gate_px: float = 40.0):
        self.gate_px = gate_px
        self.last: dict[str, Ball] = {}

    def update(self, balls) -> dict[str, Ball]:
        if len(balls) >= 2:
            roles = assign_left_to_right(balls)
        elif len(balls) == 1:
            roles = self._match_single(balls[0])
        else:
            roles = {}
        self.last.update(roles)
        return roles

    def _match_single(self, ball):
        if len(self.last) <= 1:
            # Only one role ever seen: a lone ball is that role even after a jump (ball moved by
            # hand, camera turned to another search pose). The gate only separates A from B.
            return {next(iter(self.last), "A"): ball}
        role, ref = min(self.last.items(), key=lambda item: hypot(item[1].u - ball.u, item[1].v - ball.v))
        if hypot(ref.u - ball.u, ref.v - ball.v) <= self.gate_px:
            return {role: ball}
        return {}
