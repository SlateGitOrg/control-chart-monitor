"""Command line interface.

``control-chart-monitor generate | phase1 | monitor | arl | target | ...``
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import typer

from . import timeline as tl
from .arl import DEFAULT_SUBGROUPS, rule1_arl, simulate_arl
from .config import load_rules
from .export import analyse, build_tables, write_tables
from .generate import DEFAULT_SEED, write_dataset
from .legacy import legacy_signals
from .monitor import Signal
from .rules import RULE_TEXT, parse_rule_set
from .store import open_dataset
from .target import line_targets, resolve_window
from .validate import validate_project

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)

DataOpt = typer.Option("data", "--data", help="Directory with subgroups.csv and changeovers.csv.")
RulesOpt = typer.Option("packrules.yaml", "--packrules", help="Pack rules and line economics.")

# Published ARL0 of the four Western Electric rules combined (Champ and Woodall, 1987).
PUBLISHED_WE_ARL0 = 91.75


def _table(headers: list[str], rows: list[list[str]], right: set[int] | None = None) -> str:
    right = right or set()
    widths = [
        max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)
    ]

    def fmt(cells: list[str]) -> str:
        parts = [
            c.rjust(w) if i in right else c.ljust(w)
            for i, (c, w) in enumerate(zip(cells, widths, strict=True))
        ]
        return "  ".join(parts).rstrip()

    return "\n".join([fmt(headers), fmt(["-" * w for w in widths]), *(fmt(r) for r in rows)])


@app.command()
def generate(
    out: Path = typer.Option(Path("data"), "--out", help="Output directory."),
    seed: int = typer.Option(DEFAULT_SEED, help="Seed of the generator."),
) -> None:
    """Write the synthetic subgroup summaries and changeover log."""
    sub, chg = write_dataset(out, seed)
    typer.echo(f"wrote {sub} and {chg} (seed {seed})")


@app.command()
def phase1(data: Path = DataOpt, packrules: Path = RulesOpt) -> None:
    """Frozen Phase I limits per line and process period."""
    ds = open_dataset(data)
    rules = load_rules(packrules)
    periods, _, _ = analyse(ds, rules)
    rows = []
    for plist in periods.values():
        for p in plist:
            lim = p.limits
            day = tl.day_of_seq(p.start_seq)
            rows.append(
                [
                    p.period_id,
                    f"day {day}",
                    f"{lim.retained}/{lim.baseline_size}",
                    str(lim.passes),
                    f"{lim.grand_mean:.3f}",
                    f"{lim.xbar_lcl:.3f}",
                    f"{lim.xbar_ucl:.3f}",
                    f"{lim.mean_range:.3f}",
                    f"{lim.r_ucl:.3f}",
                    f"{lim.sigma_hat:.3f}",
                ]
            )
    headers = [
        "period",
        "starts",
        "kept",
        "passes",
        "CL",
        "LCL",
        "UCL",
        "Rbar",
        "R UCL",
        "sigma-hat",
    ]
    typer.echo(_table(headers, rows, right=set(range(2, 10))))


def _fmt_signal(s: Signal) -> list[str]:
    return [s.line_id, str(s.seq), s.clock, s.chart, str(s.rule), s.zone]


@app.command()
def monitor(
    data: Path = DataOpt,
    packrules: Path = RulesOpt,
    line: list[str] = typer.Option(
        None, "--line", help="Line id; repeat for several (default all)."
    ),
    show: int = typer.Option(8, help="Signals listed per line."),
    from_day: int = typer.Option(1, "--from-day", help="List signals from this production day."),
    legacy: bool = typer.Option(
        False, "--legacy", help="Compare with the plant's all-data limits."
    ),
) -> None:
    """Phase II signals against the frozen limits (X-bar rules 1-4, R-chart rule 1)."""
    ds = open_dataset(data)
    rules = load_rules(packrules)
    _, frame, _ = analyse(ds, rules)
    lines = list(line) if line else ds.line_ids()
    counts = []
    for lid in ds.line_ids():
        sub = frame[frame["line_id"] == lid]
        c = Counter(zip(sub["chart"], sub["rule"], strict=True))
        counts.append(
            [
                lid,
                str(c[("Xbar", 1)]),
                str(c[("Xbar", 2)]),
                str(c[("Xbar", 3)]),
                str(c[("Xbar", 4)]),
                str(c[("R", 1)]),
                str(len(sub)),
            ]
        )
    typer.echo(
        _table(["line", "X r1", "X r2", "X r3", "X r4", "R r1", "total"], counts, set(range(1, 7)))
    )
    for lid in lines:
        sub = frame[(frame["line_id"] == lid) & (frame["day"] >= from_day)]
        typer.echo(
            f"\n{lid}: first {min(show, len(sub))} of {len(sub)} signals from day {from_day}"
        )
        rows = [
            _fmt_signal(
                Signal(r.line_id, r.seq, r.day, r.shift, r.slot, r.period, r.chart, r.rule, r.zone)
            )
            for r in sub.head(show).itertuples(index=False)
        ]
        typer.echo(_table(["line", "subgroup", "when", "chart", "rule", "zone"], rows, {1}))
    if legacy:
        old = legacy_signals(ds, rules.subgroup_size)
        per_line = old.groupby("line_id").size().to_dict()
        rows = []
        for lid in ds.line_ids():
            sub = frame[frame["line_id"] == lid]
            x_rule1 = int(((sub["chart"] == "Xbar") & (sub["rule"] == 1)).sum())
            rows.append([lid, str(per_line.get(lid, 0)), str(x_rule1), str(len(sub))])
        typer.echo("\nPlant limits (3 SD of all bag weights, daily) vs frozen Phase I limits")
        typer.echo(
            _table(
                [
                    "line",
                    "plant X r1",
                    "control-chart-monitor X r1",
                    "control-chart-monitor all rules",
                ],
                rows,
                {1, 2, 3},
            )
        )
        typer.echo(
            "like-for-like: plant X r1 and control-chart-monitor X r1 both count "
            "subgroup means beyond 3-sigma limits;\nthe last column adds X-bar rules 2-4 "
            "and the R chart, one count per rule that fired"
        )


@app.command()
def arl(
    rule_set: list[str] = typer.Option(
        None, "--rule-set", help="Rules such as 1 or 1,2,3,4; repeatable."
    ),
    shift: list[float] = typer.Option(
        None, "--shift", help="Mean shift in standard errors; repeatable."
    ),
    subgroups: int = typer.Option(DEFAULT_SUBGROUPS, help="Subgroups simulated per row."),
    seed: int = typer.Option(DEFAULT_SEED, help="Seed of the simulation."),
) -> None:
    """Monte Carlo average run length, next to the closed form for rule 1."""
    sets = [parse_rule_set(t) for t in (rule_set or ["1", "1,2,3,4"])]
    shifts = shift if shift else [0.0, 1.0, 2.0]
    rows = []
    for rs in sets:
        for sh in shifts:
            res = simulate_arl(rs, sh, subgroups, seed)
            if rs == (1,):
                ref = f"{rule1_arl(sh):.1f}"
            elif rs == (1, 2, 3, 4) and sh == 0:
                ref = f"{PUBLISHED_WE_ARL0:.2f}*"
            else:
                ref = "-"
            rows.append(
                [",".join(map(str, rs)), f"{sh:g}", f"{res.arl:.1f}", ref, str(res.signals)]
            )
    typer.echo(
        _table(["rules", "shift (SE)", "simulated ARL", "reference", "signals"], rows, {1, 2, 3, 4})
    )
    typer.echo(f"{subgroups:,} subgroups per row, seed {seed}")
    typer.echo("reference: closed form 1/P(|Z+shift|>3) for rule 1; * published combined rules 1-4")
    for r in sorted({r for rs in sets for r in rs}):
        typer.echo(f"rule {r}: {RULE_TEXT[r]}")


@app.command()
def target(
    data: Path = DataOpt,
    packrules: Path = RulesOpt,
    days: str = typer.Option(None, "--days", help="Day range for sigma-hat and mean, e.g. 1-39."),
    last: int = typer.Option(10, help="Trailing production days when --days is not given."),
) -> None:
    """Lowest legal fill target per line and the annual giveaway saving."""
    ds = open_dataset(data)
    rules = load_rules(packrules)
    first, final = resolve_window(ds, days, last)
    rows = []
    for t in line_targets(ds, rules, first, final):
        rows.append(
            [
                t.line_id,
                f"{t.nominal_g:g}",
                f"{t.sigma_hat:.3f}",
                f"{t.current_mean:.3f}",
                f"{t.legal_target:.3f}",
                t.binding,
                f"{t.share_below_t1 * 100:.2f}%",
                f"{t.annual_saving:,.0f}",
            ]
        )
    typer.echo(f"days {first}-{final}")
    headers = [
        "line",
        "nominal g",
        "sigma-hat",
        "current mean",
        "legal target",
        "set by",
        "below T1",
        "annual saving",
    ]
    typer.echo(_table(headers, rows, set(range(1, 8)) - {5}))
    typer.echo("negative saving: the line fills below its legal target")


@app.command("export-pbi")
def export_pbi(
    data: Path = DataOpt,
    packrules: Path = RulesOpt,
    out: Path = typer.Option(Path("powerbi/data"), "--out", help="Power BI data folder."),
    days: str = typer.Option(
        None, "--days", help="Target window, e.g. 51-60 (default last 10 days)."
    ),
) -> None:
    """Write DimLine, DimProduct, DimDate, DimShift and the four fact tables."""
    ds = open_dataset(data)
    tables = build_tables(ds, load_rules(packrules), days)
    paths = write_tables(tables, out)
    total = sum(p.stat().st_size for p in paths)
    for name, path in zip(tables, paths, strict=True):
        typer.echo(f"{path.name:<20}{len(tables[name]):>8} rows")
    typer.echo(f"{total:,} bytes in {out}")


@app.command("validate-pbi")
def validate_pbi(
    project: Path = typer.Option(Path("powerbi/PackingSPC.pbip"), "--project"),
    data: Path = typer.Option(Path("powerbi/data"), "--data"),
) -> None:
    """Check the PBIP project statically against the exported CSVs and the metric registry."""
    rep = validate_project(project, data)
    for err in rep.errors:
        typer.echo(f"FAIL {err}")
    c = rep.counts
    typer.echo(
        f"{'PASS' if rep.ok else 'FAIL'}: {c.get('tables', 0)} tables, {c.get('relationships', 0)} "
        f"relationships, {c.get('measures', 0)} measures, {c.get('pages', 0)} pages, "
        f"{c.get('visuals', 0)} visuals, {c.get('data_bytes', 0):,} data bytes"
    )
    raise typer.Exit(0 if rep.ok else 1)


if __name__ == "__main__":
    app()
