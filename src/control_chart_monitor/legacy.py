"""The plant's original chart: subgroup means against +/- 3 SD of all bag weights, daily.

Each morning the limits are recomputed from every bag weight recorded so far (through the
previous day; day 1 uses its own weights). The standard deviation of all bag weights is rebuilt
exactly from the per-subgroup mean and standard deviation:

    SS_total = sum((n - 1) x s_i^2) + n x sum((m_i - grand mean)^2)

Individual bag weights are never needed. The limits are about sqrt(n) times too wide for a
chart of subgroup means, and a mean shift widens them further.
"""

from __future__ import annotations

import pandas as pd

from .store import Dataset

__all__ = ["legacy_limits", "legacy_signals"]

_LIMITS_SQL = """
WITH per_day AS (
    SELECT line_id, day, count(*) AS k, sum(mean_g) AS sm, sum(mean_g * mean_g) AS sm2,
           sum(({n} - 1) * sd_g * sd_g) AS ssw
    FROM subgroups GROUP BY line_id, day
), cum AS (
    SELECT line_id, day,
           sum(k) OVER w AS k, sum(sm) OVER w AS sm, sum(sm2) OVER w AS sm2, sum(ssw) OVER w AS ssw
    FROM per_day
    WINDOW w AS (PARTITION BY line_id ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
), basis AS (
    SELECT line_id, day,
           coalesce(lag(k) OVER p, k) AS k, coalesce(lag(sm) OVER p, sm) AS sm,
           coalesce(lag(sm2) OVER p, sm2) AS sm2, coalesce(lag(ssw) OVER p, ssw) AS ssw
    FROM cum WINDOW p AS (PARTITION BY line_id ORDER BY day)
)
SELECT line_id, day, sm / k AS centre,
       sqrt((ssw + {n} * (sm2 - sm * sm / k)) / ({n} * k - 1)) AS sd
FROM basis ORDER BY line_id, day
"""


def legacy_limits(ds: Dataset, n: int = 5) -> pd.DataFrame:
    """Daily all-weights limits per line: centre, SD of all bag weights, LCL and UCL."""
    df = ds.con.execute(_LIMITS_SQL.format(n=int(n))).df()
    df["lcl"] = df["centre"] - 3.0 * df["sd"]
    df["ucl"] = df["centre"] + 3.0 * df["sd"]
    return df


def legacy_signals(ds: Dataset, n: int = 5) -> pd.DataFrame:
    """Subgroups whose mean is outside the legacy limits of their day."""
    limits = legacy_limits(ds, n)
    sub = ds.subgroups()
    merged = sub.merge(limits, on=["line_id", "day"], how="left")
    out = merged[(merged["mean_g"] > merged["ucl"]) | (merged["mean_g"] < merged["lcl"])]
    return out[["line_id", "seq", "day", "mean_g", "lcl", "ucl"]].reset_index(drop=True)
