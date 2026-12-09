from __future__ import annotations

import re

import pytest
from typer.testing import CliRunner

from control_chart_monitor.cli import app

runner = CliRunner()


def clean(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return re.sub(r"[ \t]+", " ", text)


def invoke(*args: str):
    result = runner.invoke(app, list(args))
    return result.exit_code, clean(result.output)


@pytest.fixture(scope="module")
def paths(data_dir, root):
    return ["--data", str(data_dir), "--packrules", str(root / "packrules.yaml")]


def test_generate_writes_both_files(tmp_path):
    code, out = invoke("generate", "--out", str(tmp_path / "d"), "--seed", "3")
    assert code == 0
    assert "seed 3" in out
    assert (tmp_path / "d" / "subgroups.csv").exists()
    assert (tmp_path / "d" / "changeovers.csv").exists()


def test_phase1_lists_seven_periods(paths):
    code, out = invoke("phase1", *paths)
    assert code == 0
    assert out.count("-P") == 7
    assert "L6-P2 day 30" in out


def test_monitor_lists_signals_for_selected_lines(paths):
    code, out = invoke(
        "monitor", *paths, "--line", "L2", "--show", "3", "--from-day", "12", "--legacy"
    )
    assert code == 0
    assert re.search(r"L2: first 3 of \d+ signals from day 12", out)
    assert "day 12 10:00 Xbar 1 beyond-upper" in out
    assert "plant X r1" in out
    assert "control-chart-monitor X r1" in out
    assert "L4: first" not in out


def test_arl_prints_simulated_and_closed_form(paths):
    code, out = invoke(
        "arl",
        "--rule-set",
        "1",
        "--shift",
        "0",
        "--shift",
        "1",
        "--subgroups",
        "40000",
        "--seed",
        "5",
    )
    assert code == 0
    assert "370.4" in out and "43.9" in out
    assert "40,000 subgroups per row, seed 5" in out


def test_arl_rejects_unknown_rule():
    code, _ = invoke("arl", "--rule-set", "1,9")
    assert code != 0


def test_target_default_window_and_explicit_days(paths):
    code, out = invoke("target", *paths)
    assert code == 0 and "days 51-60" in out
    code, out = invoke("target", *paths, "--days", "1-39")
    assert code == 0 and "days 1-39" in out
    assert re.search(r"L5 40 1\.\d+ 40\.\d+ 40\.000 nominal", out)


def test_export_then_validate(paths, tmp_path, root):
    out_dir = tmp_path / "pbi"
    code, out = invoke("export-pbi", *paths, "--out", str(out_dir))
    assert code == 0 and "FactSubgroup.csv 23040 rows" in out
    code, out = invoke(
        "validate-pbi",
        "--project",
        str(root / "powerbi" / "PackingSPC.pbip"),
        "--data",
        str(out_dir),
    )
    assert code == 0
    assert "PASS: 8 tables, 7 relationships, 14 measures, 3 pages, 11 visuals" in out


def test_validate_fails_with_a_nonzero_exit_code(tmp_path, root, paths):
    out_dir = tmp_path / "pbi"
    invoke("export-pbi", *paths, "--out", str(out_dir))
    (out_dir / "DimShift.csv").unlink()
    code, out = invoke(
        "validate-pbi",
        "--project",
        str(root / "powerbi" / "PackingSPC.pbip"),
        "--data",
        str(out_dir),
    )
    assert code == 1
    assert "FAIL [data] DimShift.csv is missing" in out
