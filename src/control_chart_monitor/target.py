"""Cheapest legal fill target under the average-quantity rules, and the giveaway it prices."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from scipy.stats import norm

from .config import PackRules
from .constants import constants_for
from .store import Dataset

DEFAULT_WINDOW_DAYS = 10

__all__ = ["TargetRow", "legal_target", "line_targets", "parse_day_range", "resolve_window"]


@dataclass(frozen=True)
class TargetRow:
    line_id: str
    product_id: str
    first_day: int
    last_day: int
    nominal_g: float
    tne_g: float
    t1_g: float
    t2_g: float
    mean_range: float
    sigma_hat: float
    current_mean: float
    legal_target: float
    binding: str  # which condition sets the target: nominal, T1 or T2
    share_below_t1: float  # share of packs below T1 at the current mean (normal model)
    packs_per_year: float
    cost_per_gram: float

    @property
    def gap_g(self) -> float:
        """Current mean minus the legal target; negative means the line under-fills."""
        return self.current_mean - self.legal_target

    @property
    def annual_saving(self) -> float:
        """(current mean - target) x packs per year x cost per gram; negative if under target.

        Assumes the line can run exactly at the legal target, with no margin for mean-control
        error, so it is an upper bound on what is recoverable.
        """
        return self.gap_g * self.packs_per_year * self.cost_per_gram


def legal_target(
    nominal: float, tne: float, sigma: float, max_share_below_t1: float, t2_probability: float
) -> tuple[float, str]:
    """max(nominal, T1 + z(1 - share) x sigma, T2 + z(1 - p) x sigma) and the binding condition."""
    t1 = nominal - tne
    t2 = nominal - 2.0 * tne
    z1 = float(norm.ppf(1.0 - max_share_below_t1))
    z2 = float(norm.ppf(1.0 - t2_probability))
    candidates = [(nominal, "nominal"), (t1 + z1 * sigma, "T1"), (t2 + z2 * sigma, "T2")]
    best = max(candidates, key=lambda c: c[0])
    return best


def parse_day_range(text: str) -> tuple[int, int]:
    """Parse ``"51-60"`` (or a single day ``"7"``) into inclusive first and last day."""
    parts = text.strip().split("-")
    try:
        first = int(parts[0])
        last = int(parts[1]) if len(parts) == 2 else first
    except (ValueError, IndexError):
        raise ValueError(f"days must look like 51-60 or 7, got {text!r}") from None
    if len(parts) > 2 or first < 1 or last < first:
        raise ValueError(f"invalid day range {text!r}")
    return first, last


def resolve_window(
    ds: Dataset, days: str | None, last: int = DEFAULT_WINDOW_DAYS
) -> tuple[int, int]:
    """Explicit day range, or the trailing ``last`` production days of the data set."""
    if days:
        return parse_day_range(days)
    final = int(ds.con.execute("SELECT max(day) FROM subgroups").fetchone()[0])
    return max(1, final - last + 1), final


def line_targets(ds: Dataset, rules: PackRules, first_day: int, last_day: int) -> list[TargetRow]:
    """One row per line: sigma-hat and current mean over the window, legal target, giveaway."""
    d2 = constants_for(rules.subgroup_size).d2
    stats = ds.con.execute(
        "SELECT line_id, avg(range_g) AS mean_range, avg(mean_g) AS current_mean "
        "FROM subgroups WHERE day BETWEEN ? AND ? GROUP BY line_id ORDER BY line_id",
        [first_day, last_day],
    ).df()
    rows: list[TargetRow] = []
    for rec in stats.itertuples(index=False):
        line = rules.lines[rec.line_id]
        product = rules.products[line.product_id]
        tne = rules.tne(product.nominal_g)
        sigma = float(rec.mean_range) / d2
        target, binding = legal_target(
            product.nominal_g, tne, sigma, rules.max_share_below_t1, rules.t2_never_probability
        )
        t1 = product.nominal_g - tne
        rows.append(
            TargetRow(
                line_id=rec.line_id,
                product_id=product.product_id,
                first_day=first_day,
                last_day=last_day,
                nominal_g=product.nominal_g,
                tne_g=tne,
                t1_g=t1,
                t2_g=product.nominal_g - 2.0 * tne,
                mean_range=float(rec.mean_range),
                sigma_hat=sigma,
                current_mean=float(rec.current_mean),
                legal_target=target,
                binding=binding,
                share_below_t1=float(norm.cdf((t1 - float(rec.current_mean)) / sigma)),
                packs_per_year=line.packs_per_year,
                cost_per_gram=line.cost_per_gram,
            )
        )
    return rows


def targets_frame(rows: list[TargetRow]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "line_id": r.line_id,
                "sigma_hat": r.sigma_hat,
                "current_mean": r.current_mean,
                "legal_target": r.legal_target,
                "annual_saving": r.annual_saving,
            }
            for r in rows
        ]
    )
