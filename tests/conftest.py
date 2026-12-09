from __future__ import annotations

from pathlib import Path

import pytest

from control_chart_monitor.config import load_rules
from control_chart_monitor.export import analyse, build_tables
from control_chart_monitor.generate import write_dataset
from control_chart_monitor.store import open_dataset

ROOT = Path(__file__).resolve().parents[1]
PACKRULES = ROOT / "packrules.yaml"


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("raw")
    write_dataset(out)
    return out


@pytest.fixture(scope="session")
def rules():
    return load_rules(PACKRULES)


@pytest.fixture(scope="session")
def dataset(data_dir):
    return open_dataset(data_dir)


@pytest.fixture(scope="session")
def analysis(dataset, rules):
    periods, signals, targets = analyse(dataset, rules)
    return periods, signals, targets


@pytest.fixture(scope="session")
def tables(dataset, rules):
    return build_tables(dataset, rules)
