"""Phase II: evaluate every later subgroup against the frozen limits of its process period."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import timeline as tl
from .phase1 import PeriodLimits
from .rules import XbarRules, r_chart_signal

__all__ = ["Signal", "monitor_line", "signals_frame"]


@dataclass(frozen=True)
class Signal:
    line_id: str
    seq: int
    day: int
    shift: int
    slot: int
    period: int
    chart: str  # "Xbar" or "R"
    rule: int
    zone: str

    @property
    def clock(self) -> str:
        return f"day {self.day} {tl.clock_of(self.shift, self.slot)}"


def monitor_line(
    subgroups: pd.DataFrame,
    periods: list[PeriodLimits],
    rules: tuple[int, ...] = (1, 2, 3, 4),
) -> list[Signal]:
    """Signals for one line: X-bar rules 1-4 and R-chart rule 1 on every post-baseline subgroup.

    Each period starts with fresh rule state; the X-bar counters also restart after every
    X-bar signal. An R-chart signal does not touch the X-bar counters.
    """
    signals: list[Signal] = []
    for p in periods:
        lim = p.limits
        engine = XbarRules(lim.grand_mean, lim.sigma_xbar, rules)
        window = subgroups[
            (subgroups["line_id"] == p.line_id)
            & (subgroups["seq"] > p.baseline_end_seq)
            & (subgroups["seq"] <= p.end_seq)
        ].sort_values("seq")
        for row in window.itertuples(index=False):
            for fired in engine.step(float(row.mean_g)):
                signals.append(
                    Signal(
                        p.line_id,
                        int(row.seq),
                        int(row.day),
                        int(row.shift),
                        int(row.slot),
                        p.period,
                        "Xbar",
                        fired.rule,
                        fired.zone,
                    )
                )
            zone = r_chart_signal(float(row.range_g), lim.r_lcl, lim.r_ucl)
            if zone is not None:
                signals.append(
                    Signal(
                        p.line_id,
                        int(row.seq),
                        int(row.day),
                        int(row.shift),
                        int(row.slot),
                        p.period,
                        "R",
                        1,
                        zone,
                    )
                )
    return sorted(signals, key=lambda s: (s.line_id, s.seq, s.chart, s.rule))


def signals_frame(signals: list[Signal]) -> pd.DataFrame:
    cols = ["line_id", "seq", "day", "shift", "slot", "period", "chart", "rule", "zone"]
    return pd.DataFrame([[getattr(s, c) for c in cols] for s in signals], columns=cols)
