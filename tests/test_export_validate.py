from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

from control_chart_monitor.export import write_tables
from control_chart_monitor.metrics import METRIC_NAMES, reference_aggregates, reference_point
from control_chart_monitor.schema import MAX_DATA_BYTES, TABLES
from control_chart_monitor.validate import parse_model, validate_project


@pytest.fixture(scope="session")
def fresh(tables, tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("fresh")
    write_tables(tables, out)
    return out


@pytest.fixture
def project_copy(root, fresh, tmp_path) -> tuple[Path, Path]:
    shutil.copytree(root / "powerbi", tmp_path / "powerbi", ignore=shutil.ignore_patterns("data"))
    shutil.copytree(fresh, tmp_path / "data")
    return tmp_path / "powerbi" / "PackingSPC.pbip", tmp_path / "data"


def test_committed_csvs_equal_a_fresh_export(root, fresh):
    # Byte equality relies on numpy and pandas float behaviour, so CI installs the versions
    # pinned in uv.lock; with other versions this test may need the CSVs regenerated.
    committed = sorted((root / "powerbi" / "data").glob("*.csv"))
    assert [p.name for p in committed] == sorted(f"{t}.csv" for t in TABLES)
    for path in committed:
        assert path.read_bytes() == (fresh / path.name).read_bytes(), path.name


def test_committed_project_validates(root):
    rep = validate_project(root / "powerbi" / "PackingSPC.pbip", root / "powerbi" / "data")
    assert rep.errors == []
    assert rep.counts["measures"] == len(METRIC_NAMES) == 14
    assert rep.counts["tables"] == 8


def test_data_folder_is_under_the_size_budget(root):
    total = sum(p.stat().st_size for p in (root / "powerbi" / "data").glob("*.csv"))
    assert total < MAX_DATA_BYTES == 1_500_000


def test_export_row_counts_and_schema(tables):
    assert {n: list(df.columns) for n, df in tables.items()} == {
        n: [c for c, _ in cols] for n, cols in TABLES.items()
    }
    assert len(tables["FactSubgroup"]) == 23040
    assert len(tables["FactLimits"]) == 7
    assert len(tables["DimLine"]) == 6 and len(tables["FactTarget"]) == 6
    assert len(tables["DimDate"]) == 60


def test_phase_labels_split_baseline_and_monitored_subgroups(tables):
    sub = tables["FactSubgroup"]
    assert (sub["Phase"] == "I").sum() == 7 * 25
    assert sub["SubgroupKey"].is_unique
    l6 = sub[sub["LineKey"] == 6]
    assert set(l6["PeriodKey"]) == {61, 62}


def test_stdevx_limit_measure_fails_the_lint(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactLimits.tmdl"
    text = path.read_text(encoding="utf-8")
    bad = text.replace(
        "measure UCL = CALCULATE(SELECTEDVALUE(FactLimits[XbarUCL]), "
        "TREATAS(VALUES(FactSubgroup[PeriodKey]), FactLimits[PeriodKey]))",
        "measure UCL = AVERAGE(FactSubgroup[Mean]) "
        "+ 3 * STDEVX.P(FactSubgroup, FactSubgroup[Mean])",
    )
    assert bad != text
    path.write_text(bad, encoding="utf-8")
    rep = validate_project(pbip, data)
    assert not rep.ok
    assert any(e.startswith("[lint]") and "UCL" in e for e in rep.errors)


def test_plain_stdev_over_subgroup_data_also_fails(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactSubgroup.tmdl"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("AVERAGE(FactSubgroup[Range])", "STDEV.S(FactSubgroup[Range])"),
        encoding="utf-8",
    )
    rep = validate_project(pbip, data)
    assert any(e.startswith("[lint]") for e in rep.errors)


def test_stdev_over_a_dimension_column_also_fails(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactSubgroup.tmdl"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace(
            "AVERAGE(FactSubgroup[Range])",
            "STDEVX.S(VALUES(DimDate[Date]), [Subgroup Mean])",
        ),
        encoding="utf-8",
    )
    rep = validate_project(pbip, data)
    assert any(e.startswith("[lint]") for e in rep.errors)


def test_missing_column_fails(project_copy):
    pbip, data = project_copy
    path = data / "FactSubgroup.csv"
    df = pd.read_csv(path).drop(columns=["Range"])
    df.to_csv(path, index=False, lineterminator="\n")
    rep = validate_project(pbip, data)
    assert any(e.startswith("[header]") and "Range" in e for e in rep.errors)


def test_bad_cell_type_fails(project_copy):
    pbip, data = project_copy
    path = data / "FactTarget.csv"
    df = pd.read_csv(path, dtype=str)
    df.loc[0, "CurrentMean"] = "heavy"
    df.to_csv(path, index=False, lineterminator="\n")
    rep = validate_project(pbip, data)
    assert any(e.startswith("[types]") and "CurrentMean" in e for e in rep.errors)


def test_unregistered_measure_fails(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactSignal.tmdl"
    text = path.read_text(encoding="utf-8")
    extra = "\tmeasure 'Signals Doubled' = [Signals] * 2\n\t\tformatString: 0\n\n"
    path.write_text(
        text.replace("\tcolumn SignalKey", extra + "\tcolumn SignalKey", 1), encoding="utf-8"
    )
    rep = validate_project(pbip, data)
    assert any("Signals Doubled" in e and e.startswith("[registry]") for e in rep.errors)


def test_registered_measure_missing_from_the_model_fails(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactTarget.tmdl"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    out, skip = [], False
    for line in lines:
        if line.startswith("\tmeasure 'Target Gap g'"):
            skip = True
            continue
        if skip and line.startswith("\t\t"):
            continue
        skip = False
        out.append(line)
    path.write_text("".join(out), encoding="utf-8")
    rep = validate_project(pbip, data)
    assert any("Target Gap g" in e and e.startswith("[registry]") for e in rep.errors)


def test_dax_reference_to_a_missing_column_fails(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactSubgroup.tmdl"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("FactSubgroup[Mean])", "FactSubgroup[Weight])", 1), encoding="utf-8"
    )
    rep = validate_project(pbip, data)
    assert any(e.startswith("[dax]") and "Weight" in e for e in rep.errors)


def test_report_binding_to_a_missing_field_fails(project_copy):
    pbip, data = project_copy
    visual = next((pbip.parent / "PackingSPC.Report").rglob("xbarChart01/visual.json"))
    visual.write_text(
        visual.read_text(encoding="utf-8").replace('"Property": "UCL"', '"Property": "UCL99"'),
        encoding="utf-8",
    )
    rep = validate_project(pbip, data)
    assert any(e.startswith("[binding]") and "UCL99" in e for e in rep.errors)


def test_limit_columns_must_not_aggregate(project_copy):
    pbip, data = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "tables" / "FactLimits.tmdl"
    text = path.read_text(encoding="utf-8")
    start = text.index("column XbarUCL")
    patched = text[:start] + text[start:].replace("summarizeBy: none", "summarizeBy: sum", 1)
    path.write_text(patched, encoding="utf-8")
    rep = validate_project(pbip, data)
    assert any(e.startswith("[lint]") and "XbarUCL" in e for e in rep.errors)


def test_orphan_foreign_key_fails(project_copy):
    pbip, data = project_copy
    path = data / "FactSubgroup.csv"
    df = pd.read_csv(path)
    df.loc[0, "LineKey"] = 99
    df.to_csv(path, index=False, lineterminator="\n")
    rep = validate_project(pbip, data)
    assert any(e.startswith("[relationship]") for e in rep.errors)


def test_model_parser_reads_measures_and_relationships(root):
    model = parse_model(root / "powerbi" / "PackingSPC.SemanticModel")
    assert len(model.relationships) == 7
    assert model.tables["FactLimits"].measures["UCL"].expression.startswith("CALCULATE(")
    assert model.tables["FactLimits"].columns["XbarUCL"].summarize_by == "none"
    assert "TREATAS" in model.tables["FactLimits"].measures["CL"].expression


def test_reference_metrics_agree_with_the_analysis(tables, analysis):
    periods, signals, targets = analysis
    agg = reference_aggregates(tables)
    assert agg["Signals"] == len(signals)
    phase2 = (tables["FactSubgroup"]["Phase"] == "II").sum()
    assert agg["Signals per 100 Subgroups"] == pytest.approx(
        100 * tables["FactSignal"]["SubgroupKey"].nunique() / phase2
    )
    cost = sum(max(0.0, t.gap_g) * t.packs_per_year * t.cost_per_gram for t in targets)
    assert agg["Giveaway Cost"] == pytest.approx(cost, rel=1e-4)
    l5 = reference_aggregates(tables, line_key=5)
    assert l5["Giveaway Cost"] == 0.0
    assert l5["Target Gap g"] < 0
    assert l5["Packs Below T1 %"] > 0.025


def test_reference_point_reads_the_limits_of_the_points_own_period(tables, analysis):
    periods, _, _ = analysis
    sub = tables["FactSubgroup"]
    early = int(sub[(sub["LineKey"] == 6) & (sub["Seq"] == 100)]["SubgroupKey"].iloc[0])
    late = int(sub[(sub["LineKey"] == 6) & (sub["Seq"] == 3000)]["SubgroupKey"].iloc[0])
    p_early, p_late = reference_point(tables, early), reference_point(tables, late)
    assert p_early["UCL"] == pytest.approx(periods["L6"][0].limits.xbar_ucl, abs=1e-4)
    assert p_late["UCL"] == pytest.approx(periods["L6"][1].limits.xbar_ucl, abs=1e-4)
    assert p_early["UCL"] > p_late["UCL"] + 1.0
    assert set(p_early) == {m for m in METRIC_NAMES if m not in reference_aggregates(tables)}


def test_description_after_its_object_fails(project_copy):
    pbip, _ = project_copy
    path = pbip.parent / "PackingSPC.SemanticModel" / "definition" / "expressions.tmdl"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines = [*lines[1:], "\t" + lines[0]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rep = validate_project(pbip, project_copy[1])
    assert any(e.startswith("[tmdl]") and "expressions.tmdl" in e for e in rep.errors)


def test_line_slicer_is_single_select_with_a_default_line(root):
    import json

    visual = next((root / "powerbi").rglob("lineSlicer01/visual.json"))
    objects = json.loads(visual.read_text(encoding="utf-8"))["visual"]["objects"]
    selection = objects["selection"][0]["properties"]
    assert selection["singleSelect"]["expr"]["Literal"]["Value"] == "true"
    assert selection["strictSingleSelect"]["expr"]["Literal"]["Value"] == "true"
    condition = objects["general"][0]["properties"]["filter"]["filter"]["Where"][0]["Condition"]
    default = condition["In"]["Values"][0]
    assert [v["Literal"]["Value"] for v in default] == ["'Line 2'"]


def test_signal_rate_counts_subgroups_not_firings(tables):
    signals = tables["FactSignal"]
    assert signals["SubgroupKey"].nunique() < len(signals)
    agg = reference_aggregates(tables)
    assert agg["Signals"] == len(signals)
    assert (
        agg["Signals per 100 Subgroups"]
        < 100 * len(signals) / (tables["FactSubgroup"]["Phase"] == "II").sum()
    )


def test_slicer_default_filter_bound_to_a_missing_column_fails(project_copy):
    pbip, data = project_copy
    visual = next(pbip.parent.rglob("lineSlicer01/visual.json"))
    text = visual.read_text(encoding="utf-8")
    visual.write_text(
        text.replace('"Property": "LineName"', '"Property": "NoSuchColumn"', 1), encoding="utf-8"
    )
    rep = validate_project(pbip, data)
    assert any(e.startswith("[binding]") and "NoSuchColumn" in e for e in rep.errors)
