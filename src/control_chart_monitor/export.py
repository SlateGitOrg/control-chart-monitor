"""Build the Power BI star schema from the analysis results and write it as CSV."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import timeline as tl
from .config import PackRules
from .monitor import monitor_line
from .phase1 import PeriodLimits, line_period_limits
from .schema import TABLES
from .store import Dataset
from .target import TargetRow, line_targets, resolve_window

__all__ = ["build_tables", "write_tables", "line_keys", "analyse"]

_DECIMALS = 4


def line_keys(rules: PackRules) -> dict[str, int]:
    """LineKey (1-based, in packrules.yaml order) per line id."""
    return {lid: i for i, lid in enumerate(rules.lines, start=1)}


def analyse(
    ds: Dataset, rules: PackRules, days: str | None = None
) -> tuple[dict[str, list[PeriodLimits]], pd.DataFrame, list[TargetRow]]:
    """Phase I limits per line, the Phase II signal frame and the line targets."""
    from .monitor import signals_frame

    sub = ds.subgroups()
    chg = ds.changeovers()
    periods = {lid: line_period_limits(sub, chg, lid, rules.subgroup_size) for lid in ds.line_ids()}
    signals = []
    for plist in periods.values():
        signals.extend(monitor_line(sub, plist))
    first, last = resolve_window(ds, days)
    return periods, signals_frame(signals), line_targets(ds, rules, first, last)


def _dim_tables(rules: PackRules, days: int) -> dict[str, pd.DataFrame]:
    keys = line_keys(rules)
    product_keys = {pid: i for i, pid in enumerate(rules.products, start=1)}
    dim_line = pd.DataFrame(
        [
            {
                "LineKey": keys[lid],
                "LineId": lid,
                "LineName": ln.name,
                "ProductKey": product_keys[ln.product_id],
                "PacksPerMinute": ln.packs_per_minute,
                "RunHoursPerYear": ln.run_hours_per_year,
                "CostPerGram": ln.cost_per_gram,
            }
            for lid, ln in rules.lines.items()
        ]
    )
    dim_product = pd.DataFrame(
        [
            {
                "ProductKey": product_keys[pid],
                "ProductId": pid,
                "ProductName": p.name,
                "NominalG": p.nominal_g,
                "TneG": rules.tne(p.nominal_g),
                "T1G": p.nominal_g - rules.tne(p.nominal_g),
                "T2G": p.nominal_g - 2 * rules.tne(p.nominal_g),
            }
            for pid, p in rules.products.items()
        ]
    )
    dim_date = pd.DataFrame(
        [
            {
                "DateKey": tl.date_key(d),
                "Date": tl.date_of_day(d).isoformat(),
                "DayNumber": d,
                "WeekdayName": tl.date_of_day(d).strftime("%A"),
            }
            for d in range(1, days + 1)
        ]
    )
    dim_shift = pd.DataFrame(
        [
            {"ShiftKey": s, "ShiftName": f"Shift {s}", "StartTime": tl.clock_of(s, 0)}
            for s in range(1, tl.SHIFTS + 1)
        ]
    )
    return {
        "DimLine": dim_line,
        "DimProduct": dim_product,
        "DimDate": dim_date,
        "DimShift": dim_shift,
    }


def build_tables(ds: Dataset, rules: PackRules, days: str | None = None) -> dict[str, pd.DataFrame]:
    """All eight Power BI tables, columns in the order of ``schema.TABLES``."""
    keys = line_keys(rules)
    periods, signals, targets = analyse(ds, rules, days)
    sub = ds.subgroups()
    n_days = int(sub["day"].max())
    tables = _dim_tables(rules, n_days)

    period_rows = []
    sub_frames = []
    for lid, plist in periods.items():
        lk = keys[lid]
        line = sub[sub["line_id"] == lid]
        for p in plist:
            lim = p.limits
            period_key = lk * 10 + p.period
            period_rows.append(
                {
                    "PeriodKey": period_key,
                    "LineKey": lk,
                    "PeriodId": p.period_id,
                    "PeriodNumber": p.period,
                    "StartSeq": p.start_seq,
                    "EndSeq": p.end_seq,
                    "BaselineRetained": lim.retained,
                    "Passes": lim.passes,
                    "SigmaHat": lim.sigma_hat,
                    "XbarCL": lim.grand_mean,
                    "XbarUCL": lim.xbar_ucl,
                    "XbarLCL": lim.xbar_lcl,
                    "RangeCL": lim.mean_range,
                    "RangeUCL": lim.r_ucl,
                    "RangeLCL": lim.r_lcl,
                }
            )
            part = line[(line["seq"] >= p.start_seq) & (line["seq"] <= p.end_seq)].copy()
            part["PeriodKey"] = period_key
            part["Phase"] = ["I" if s <= p.baseline_end_seq else "II" for s in part["seq"]]
            sub_frames.append(part)
    all_sub = pd.concat(sub_frames, ignore_index=True)
    all_sub["LineKey"] = all_sub["line_id"].map(keys)
    fact_sub = pd.DataFrame(
        {
            "SubgroupKey": all_sub["LineKey"] * 10000 + all_sub["seq"],
            "LineKey": all_sub["LineKey"],
            "DateKey": all_sub["day"].map(tl.date_key),
            "ShiftKey": all_sub["shift"],
            "Slot": all_sub["slot"],
            "Seq": all_sub["seq"],
            "Mean": all_sub["mean_g"],
            "Range": all_sub["range_g"],
            "PeriodKey": all_sub["PeriodKey"],
            "Phase": all_sub["Phase"],
        }
    ).sort_values("SubgroupKey", kind="stable")
    tables["FactSubgroup"] = fact_sub.reset_index(drop=True)
    tables["FactLimits"] = pd.DataFrame(period_rows)

    sig = signals.copy()
    sig["LineKey"] = sig["line_id"].map(keys)
    sig = sig.sort_values(["LineKey", "seq", "chart", "rule"], kind="stable").reset_index(drop=True)
    tables["FactSignal"] = pd.DataFrame(
        {
            "SignalKey": range(1, len(sig) + 1),
            "LineKey": sig["LineKey"],
            "SubgroupKey": sig["LineKey"] * 10000 + sig["seq"],
            "DateKey": sig["day"].map(tl.date_key),
            "Chart": sig["chart"],
            "Rule": sig["rule"],
            "Zone": sig["zone"],
        }
    )

    tables["FactTarget"] = pd.DataFrame(
        [
            {
                "TargetKey": i,
                "LineKey": keys[t.line_id],
                "FirstDay": t.first_day,
                "LastDay": t.last_day,
                "SigmaHat": t.sigma_hat,
                "CurrentMean": t.current_mean,
                "LegalTarget": t.legal_target,
                "T1G": t.t1_g,
                "AnnualPacks": t.packs_per_year,
                "CostPerGram": t.cost_per_gram,
                "PacksBelowT1Share": t.share_below_t1,
            }
            for i, t in enumerate(sorted(targets, key=lambda t: keys[t.line_id]), start=1)
        ]
    )
    return {name: tables[name][[c for c, _ in cols]] for name, cols in TABLES.items()}


def _format(df: pd.DataFrame, columns: list[tuple[str, str]]) -> pd.DataFrame:
    out = df.copy()
    for name, dtype in columns:
        if dtype == "double":
            out[name] = out[name].astype(float).round(_DECIMALS)
        elif dtype == "int64":
            out[name] = out[name].astype("int64")
    return out


def write_tables(tables: dict[str, pd.DataFrame], out_dir: str | Path) -> list[Path]:
    """Write one ``<Table>.csv`` per table with fixed formatting and LF line endings."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, cols in TABLES.items():
        path = out / f"{name}.csv"
        _format(tables[name], cols).to_csv(path, index=False, lineterminator="\n")
        paths.append(path)
    return paths
