"""Average run length of the Western Electric rules by seeded, vectorised Monte Carlo.

The simulation uses known in-control parameters, so a subgroup mean is standard normal in
standard-error units (shifted by the chosen amount). Many independent lanes advance one
subgroup at a time in lock step; a lane that signals restarts with an empty history, exactly
as the monitor does. Run lengths between signals are then independent, so the ARL is the
number of subgroups simulated divided by the number of signals.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import norm

from .rules import XbarRules

DEFAULT_SUBGROUPS = 200_000
DEFAULT_LANES = 200
HISTORY = 8

__all__ = ["ArlResult", "rule1_arl", "signals_vectorised", "signals_sequential", "simulate_arl"]


@dataclass(frozen=True)
class ArlResult:
    rules: tuple[int, ...]
    shift: float  # mean shift in standard errors of the subgroup mean
    subgroups: int
    signals: int

    @property
    def arl(self) -> float:
        return self.subgroups / self.signals if self.signals else float("inf")


def rule1_arl(shift: float = 0.0) -> float:
    """Closed form: 1 / P(|Z + shift| > 3) for a standard normal Z."""
    p = norm.cdf(-3.0 - shift) + norm.sf(3.0 - shift)
    return float(1.0 / p)


def _any_rule(hist: np.ndarray, rules: Sequence[int]) -> np.ndarray:
    """Boolean per lane: does any selected rule fire on the newest column of ``hist``?

    ``hist`` has shape (lanes, 8) and holds the z-scores since each lane's last restart,
    NaN where no point has been seen; NaN never satisfies a comparison, so partial windows
    behave exactly like ``XbarRules``.
    """
    hit = np.zeros(hist.shape[0], dtype=bool)
    if 1 in rules:
        hit |= np.abs(hist[:, -1]) > 3
    if 2 in rules:
        w = hist[:, -3:]
        hit |= ((w > 2).sum(axis=1) >= 2) | ((w < -2).sum(axis=1) >= 2)
    if 3 in rules:
        w = hist[:, -5:]
        hit |= ((w > 1).sum(axis=1) >= 4) | ((w < -1).sum(axis=1) >= 4)
    if 4 in rules:
        hit |= (hist > 0).all(axis=1) | (hist < 0).all(axis=1)
    return hit


def signals_vectorised(z: np.ndarray, rules: Sequence[int]) -> int:
    """Total signals over a (steps, lanes) matrix of z-scores, restarting each lane on a signal."""
    steps, lanes = z.shape
    hist = np.full((lanes, HISTORY), np.nan)
    total = 0
    for t in range(steps):
        hist[:, :-1] = hist[:, 1:]
        hist[:, -1] = z[t]
        hit = _any_rule(hist, rules)
        total += int(hit.sum())
        hist[hit] = np.nan
    return total


def signals_sequential(z: np.ndarray, rules: Sequence[int]) -> int:
    """Reference implementation of ``signals_vectorised`` built on ``XbarRules``."""
    total = 0
    for lane in range(z.shape[1]):
        engine = XbarRules(0.0, 1.0, rules)
        for value in z[:, lane]:
            if engine.step(float(value)):
                total += 1
    return total


def simulate_arl(
    rules: Sequence[int],
    shift: float = 0.0,
    subgroups: int = DEFAULT_SUBGROUPS,
    seed: int = 1,
    lanes: int = DEFAULT_LANES,
) -> ArlResult:
    """Monte Carlo ARL of a rule set for a mean shift given in standard errors."""
    steps = -(-subgroups // lanes)
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((steps, lanes)) + shift
    rules_t = tuple(sorted(rules))
    return ArlResult(rules_t, shift, steps * lanes, signals_vectorised(z, rules_t))
