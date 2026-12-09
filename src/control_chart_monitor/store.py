"""DuckDB access to the raw data set: one in-memory connection per data directory."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

__all__ = ["Dataset", "open_dataset"]


class Dataset:
    """Subgroup summaries and the changeover log, queryable with SQL and as DataFrames."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        sub = self.data_dir / "subgroups.csv"
        chg = self.data_dir / "changeovers.csv"
        for path in (sub, chg):
            if not path.exists():
                raise FileNotFoundError(
                    f"{path} not found; run `control-chart-monitor generate` first"
                )
        self.con = duckdb.connect(":memory:")
        self.con.execute(
            "CREATE TABLE subgroups AS SELECT line_id, seq::INTEGER AS seq, day::INTEGER AS day, "
            "shift::INTEGER AS shift, slot::INTEGER AS slot, mean_g::DOUBLE AS mean_g, "
            "range_g::DOUBLE AS range_g, sd_g::DOUBLE AS sd_g "
            "FROM read_csv(?, header = true) ORDER BY line_id, seq",
            [str(sub)],
        )
        self.con.execute(
            "CREATE TABLE changeovers AS SELECT line_id, day::INTEGER AS day, "
            "shift::INTEGER AS shift, slot::INTEGER AS slot, kind, note "
            "FROM read_csv(?, header = true) ORDER BY line_id, day, shift, slot",
            [str(chg)],
        )

    def subgroups(self, line_id: str | None = None) -> pd.DataFrame:
        if line_id is None:
            return self.con.execute("SELECT * FROM subgroups ORDER BY line_id, seq").df()
        return self.con.execute(
            "SELECT * FROM subgroups WHERE line_id = ? ORDER BY seq", [line_id]
        ).df()

    def changeovers(self) -> pd.DataFrame:
        return self.con.execute("SELECT * FROM changeovers ORDER BY line_id, day, shift, slot").df()

    def line_ids(self) -> list[str]:
        rows = self.con.execute(
            "SELECT DISTINCT line_id FROM subgroups ORDER BY line_id"
        ).fetchall()
        return [r[0] for r in rows]


def open_dataset(data_dir: str | Path = "data") -> Dataset:
    return Dataset(data_dir)
