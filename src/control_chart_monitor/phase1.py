"""Phase I: estimate trial limits on a baseline, purge out-of-control subgroups, freeze them."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import timeline as tl
from .constants import constants_for

BASELINE_SUBGROUPS = 25
MAX_PASSES = 5

__all__ = [
    "BASELINE_SUBGROUPS",
    "MAX_PASSES",
    "Limits",
    "PeriodLimits",
    "phase1_limits",
    "process_periods",
    "line_period_limits",
]


@dataclass(frozen=True)
class Limits:
    """Frozen X-bar and R limits from a cleaned Phase I baseline."""

    n: int
    grand_mean: float
    mean_range: float
    sigma_hat: float
    xbar_ucl: float
    xbar_lcl: float
    r_ucl: float
    r_lcl: float
    baseline_size: int
    retained: int
    passes: int
    removed: tuple[tuple[int, ...], ...]  # indices (0-based, in the baseline) dropped per pass

    @property
    def sigma_xbar(self) -> float:
        """Standard error of the subgroup mean implied by the X-bar limits (half-width / 3)."""
        return (self.xbar_ucl - self.grand_mean) / 3.0


def _limits_from(means: np.ndarray, ranges: np.ndarray, n: int) -> tuple[float, ...]:
    c = constants_for(n)
    grand = float(means.mean())
    rbar = float(ranges.mean())
    return (
        grand,
        rbar,
        grand + c.A2 * rbar,
        grand - c.A2 * rbar,
        c.D4 * rbar,
        c.D3 * rbar,
    )


def phase1_limits(
    means: Sequence[float],
    ranges: Sequence[float],
    n: int = 5,
    max_passes: int = MAX_PASSES,
) -> Limits:
    """Iteratively purge subgroups outside the X-bar or R limits, then freeze the limits.

    Each pass computes limits from the retained subgroups; subgroups whose mean is outside
    grand mean +/- A2 x mean range, or whose range is outside D3 x and D4 x mean range, are
    dropped and the limits are recomputed. The loop ends when a pass drops nothing or after
    ``max_passes`` limit computations.
    """
    m = np.asarray(means, dtype=float)
    r = np.asarray(ranges, dtype=float)
    if m.shape != r.shape or m.ndim != 1 or m.size < 3:
        raise ValueError("means and ranges must be equal-length 1-D arrays of at least 3 values")
    c = constants_for(n)
    keep = np.ones(m.size, dtype=bool)
    removed: list[tuple[int, ...]] = []
    passes = 0
    grand = rbar = xu = xl = ru = rl = 0.0
    while passes < max_passes:
        passes += 1
        grand, rbar, xu, xl, ru, rl = _limits_from(m[keep], r[keep], n)
        outside = keep & ((m > xu) | (m < xl) | (r > ru) | (r < rl))
        if not outside.any() or int(keep.sum()) - int(outside.sum()) < 3:
            break
        removed.append(tuple(int(i) for i in np.flatnonzero(outside)))
        keep &= ~outside
        if passes == max_passes:  # last allowed pass dropped points: freeze on what is left
            grand, rbar, xu, xl, ru, rl = _limits_from(m[keep], r[keep], n)
    return Limits(
        n=n,
        grand_mean=grand,
        mean_range=rbar,
        sigma_hat=rbar / c.d2,
        xbar_ucl=xu,
        xbar_lcl=xl,
        r_ucl=ru,
        r_lcl=rl,
        baseline_size=int(m.size),
        retained=int(keep.sum()),
        passes=passes,
        removed=tuple(removed),
    )


@dataclass(frozen=True)
class PeriodLimits:
    """Limits for one process period of one line, plus where the period sits in the record."""

    line_id: str
    period: int  # 1-based within the line
    start_seq: int
    end_seq: int  # inclusive
    limits: Limits

    @property
    def baseline_end_seq(self) -> int:
        return self.start_seq + self.limits.baseline_size - 1

    @property
    def period_id(self) -> str:
        return f"{self.line_id}-P{self.period}"


def process_periods(
    changeovers: pd.DataFrame, line_id: str, total: int = tl.SUBGROUPS_PER_LINE
) -> list[tuple[int, int]]:
    """(start_seq, end_seq) per process period; only ``process_change`` rows start a period."""
    rows = changeovers[
        (changeovers["line_id"] == line_id) & (changeovers["kind"] == "process_change")
    ]
    starts = sorted(
        {1}
        | {tl.seq_of(int(r.day), int(r.shift), int(r.slot)) for r in rows.itertuples(index=False)}
    )
    ends = [s - 1 for s in starts[1:]] + [total]
    return list(zip(starts, ends, strict=True))


def line_period_limits(
    subgroups: pd.DataFrame, changeovers: pd.DataFrame, line_id: str, n: int = 5
) -> list[PeriodLimits]:
    """Phase I limits for every process period of a line."""
    line = subgroups[subgroups["line_id"] == line_id].sort_values("seq")
    seqs = line["seq"].to_numpy()
    out: list[PeriodLimits] = []
    for number, (start, end) in enumerate(process_periods(changeovers, line_id, int(seqs[-1])), 1):
        base = line[(line["seq"] >= start) & (line["seq"] < start + BASELINE_SUBGROUPS)]
        lim = phase1_limits(base["mean_g"].to_numpy(), base["range_g"].to_numpy(), n)
        out.append(PeriodLimits(line_id, number, start, end, lim))
    return out
