"""Western Electric run rules on a standardised X-bar chart, plus the R-chart limit rule."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["RULE_TEXT", "XbarRules", "zone_of", "r_chart_signal", "parse_rule_set"]

RULE_TEXT = {
    1: "1 point beyond 3 sigma",
    2: "2 of 3 consecutive points beyond 2 sigma, same side",
    3: "4 of 5 consecutive points beyond 1 sigma, same side",
    4: "8 consecutive points on the same side of the centre line",
}
_WINDOW = {1: 1, 2: 3, 3: 5, 4: 8}


def parse_rule_set(text: str) -> tuple[int, ...]:
    """Parse ``"1,2,3"`` into a sorted tuple of valid rule numbers."""
    rules = sorted({int(t) for t in text.replace(" ", "").split(",") if t})
    bad = [r for r in rules if r not in RULE_TEXT]
    if not rules or bad:
        raise ValueError(f"rules must be a subset of 1,2,3,4; got {text!r}")
    return tuple(rules)


def zone_of(z: float) -> str:
    """Zone label for a standardised point: C (<1 sigma), B (1-2), A (2-3) or beyond (>3)."""
    side = "upper" if z > 0 else "lower"
    a = abs(z)
    if a > 3:
        return f"beyond-{side}"
    if a > 2:
        return f"A-{side}"
    if a > 1:
        return f"B-{side}"
    return f"C-{side}"


def r_chart_signal(r: float, lcl: float, ucl: float) -> str | None:
    """Rule 1 on the R chart: the zone label when R is outside its limits, else ``None``."""
    if r > ucl:
        return "beyond-upper"
    if r < lcl:
        return "beyond-lower"
    return None


@dataclass(frozen=True)
class Fired:
    rule: int
    zone: str


class XbarRules:
    """Stateful Western Electric rule evaluation for one X-bar chart.

    The state holds only the points seen since the last signal, so every counter restarts
    after a signal and rules 2-4 can fire on a partial window (two points beyond 2 sigma
    right after a restart are 2 of the window). ``step`` returns every rule that fires on the
    new point; if any fires, the history is cleared.
    """

    def __init__(self, centre: float, sigma: float, rules: Iterable[int] = (1, 2, 3, 4)) -> None:
        if sigma <= 0:
            raise ValueError("sigma must be positive")
        self.centre = centre
        self.sigma = sigma
        self.rules = tuple(sorted(rules))
        self._history: deque[float] = deque(maxlen=max(_WINDOW[r] for r in self.rules))

    def step(self, x: float) -> list[Fired]:
        z = (x - self.centre) / self.sigma
        self._history.append(z)
        h = list(self._history)
        zone = zone_of(z)
        fired: list[Fired] = []
        for rule in self.rules:
            if self._fires(rule, h):
                fired.append(Fired(rule, zone))
        if fired:
            self._history.clear()
        return fired

    @staticmethod
    def _fires(rule: int, h: list[float]) -> bool:
        if rule == 1:
            return abs(h[-1]) > 3
        if rule == 2:
            w = h[-3:]
            return sum(v > 2 for v in w) >= 2 or sum(v < -2 for v in w) >= 2
        if rule == 3:
            w = h[-5:]
            return sum(v > 1 for v in w) >= 4 or sum(v < -1 for v in w) >= 4
        w = h[-8:]
        return len(w) == 8 and (all(v > 0 for v in w) or all(v < 0 for v in w))
