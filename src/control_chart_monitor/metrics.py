"""Registry of the Power BI measures and their Python reference implementation.

The registry is the single list of measure names. ``validate-pbi`` requires the semantic model
to define exactly these measures, and the reference functions compute the same quantities from
the exported tables so the DAX can be checked against them.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

__all__ = ["Metric", "METRICS", "METRIC_NAMES", "reference_point", "reference_aggregates"]


@dataclass(frozen=True)
class Metric:
    name: str
    table: str  # table that hosts the measure in the semantic model
    fmt: str
    description: str


METRICS: tuple[Metric, ...] = (
    Metric("Subgroup Mean", "FactSubgroup", "0.000", "Mean of the subgroup shown at a point."),
    Metric("Subgroup Range", "FactSubgroup", "0.000", "Range of the subgroup shown at a point."),
    Metric("CL", "FactLimits", "0.000", "X-bar centre line of the point's process period."),
    Metric("UCL", "FactLimits", "0.000", "Frozen X-bar upper control limit of the period."),
    Metric("LCL", "FactLimits", "0.000", "Frozen X-bar lower control limit of the period."),
    Metric("Range CL", "FactLimits", "0.000", "R-chart centre line (mean range) of the period."),
    Metric("Range UCL", "FactLimits", "0.000", "Frozen R-chart upper control limit of the period."),
    Metric("Range LCL", "FactLimits", "0.000", "Frozen R-chart lower control limit of the period."),
    Metric(
        "Signals",
        "FactSignal",
        "#,0",
        "Western Electric and R-chart rule firings, one per rule that fired.",
    ),
    Metric(
        "Signals per 100 Subgroups",
        "FactSignal",
        "0.00",
        "Distinct signalled subgroups divided by Phase II subgroups, times 100.",
    ),
    Metric(
        "Giveaway g per Pack",
        "FactTarget",
        "0.00",
        "Pack-weighted grams per pack filled above the legal target.",
    ),
    Metric("Giveaway Cost", "FactTarget", "#,0", "Annual cost of the fill above the legal target."),
    Metric(
        "Packs Below T1 %",
        "FactTarget",
        "0.00%",
        "Pack-weighted share of packs below T1 at the current mean.",
    ),
    Metric(
        "Target Gap g",
        "FactTarget",
        "0.00",
        "Pack-weighted current mean minus legal target; negative means under-filling.",
    ),
)

METRIC_NAMES = tuple(m.name for m in METRICS)


def reference_point(tables: dict[str, pd.DataFrame], subgroup_key: int) -> dict[str, float]:
    """Values of the per-point measures for one subgroup (the chart's filter context)."""
    sub = tables["FactSubgroup"]
    row = sub[sub["SubgroupKey"] == subgroup_key].iloc[0]
    lim = tables["FactLimits"]
    period = lim[lim["PeriodKey"] == row["PeriodKey"]].iloc[0]
    return {
        "Subgroup Mean": float(row["Mean"]),
        "Subgroup Range": float(row["Range"]),
        "CL": float(period["XbarCL"]),
        "UCL": float(period["XbarUCL"]),
        "LCL": float(period["XbarLCL"]),
        "Range CL": float(period["RangeCL"]),
        "Range UCL": float(period["RangeUCL"]),
        "Range LCL": float(period["RangeLCL"]),
    }


def reference_aggregates(
    tables: dict[str, pd.DataFrame], line_key: int | None = None
) -> dict[str, float]:
    """Values of the aggregate measures, optionally for a single line."""
    sub, sig, tgt = tables["FactSubgroup"], tables["FactSignal"], tables["FactTarget"]
    if line_key is not None:
        sub = sub[sub["LineKey"] == line_key]
        sig = sig[sig["LineKey"] == line_key]
        tgt = tgt[tgt["LineKey"] == line_key]
    phase2 = int((sub["Phase"] == "II").sum())
    packs = float(tgt["AnnualPacks"].sum())
    gap = tgt["CurrentMean"] - tgt["LegalTarget"]
    over = gap.clip(lower=0.0)
    return {
        "Signals": float(len(sig)),
        "Signals per 100 Subgroups": 100.0 * sig["SubgroupKey"].nunique() / phase2
        if phase2
        else float("nan"),
        "Giveaway g per Pack": float((over * tgt["AnnualPacks"]).sum() / packs),
        "Giveaway Cost": float((over * tgt["AnnualPacks"] * tgt["CostPerGram"]).sum()),
        "Packs Below T1 %": float((tgt["PacksBelowT1Share"] * tgt["AnnualPacks"]).sum() / packs),
        "Target Gap g": float((gap * tgt["AnnualPacks"]).sum() / packs),
    }
