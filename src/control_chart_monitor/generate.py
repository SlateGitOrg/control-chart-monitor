"""Seeded synthetic checkweigher data for six snack bagging lines.

Every line samples five bags every 15 minutes over 60 production days and two shifts. Individual
bag weights are drawn in memory and reduced to the subgroup mean, range and standard deviation
(rounded to three decimals); only those summaries and the changeover log are written.

Planted patterns (the analysis must recover them):

* L1 stays in control throughout.
* L2: the mean shifts by +1.2 per-bag sigma after an unlogged film-roll changeover at 10:00 on
  day 12.
* L3 runs 4 g above its optimal target.
* L4: the mean drifts by +0.05 sigma per day from day 20 (auger wear).
* L5: per-bag sigma rises 60% on day 40 (1.6 g to 2.56 g), which raises its legal target.
* L6: a logged process change on day 30 moves the mean to a new target, so a new Phase I starts.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import timeline as tl

DEFAULT_SEED = 5
SUBGROUP_SIZE = 5

SUBGROUP_COLUMNS = ["line_id", "seq", "day", "shift", "slot", "mean_g", "range_g", "sd_g"]
CHANGEOVER_COLUMNS = ["line_id", "day", "shift", "slot", "kind", "note"]


@dataclass(frozen=True)
class LineSpec:
    """Ground truth for one line: the process the generator simulates."""

    line_id: str
    mean_g: float
    sigma_g: float
    step_seq: int | None = None  # unlogged mean step starts at this seq
    step_sigma: float = 0.0  # size of the step in per-bag sigma
    drift_start_day: int | None = None  # drift begins at the start of this day
    drift_sigma_per_day: float = 0.0
    sigma_step_day: int | None = None  # per-bag sigma changes at the start of this day
    sigma_factor: float = 1.0
    change_day: int | None = None  # logged process change at the start of this day
    new_mean_g: float | None = None


LINE_SPECS: tuple[LineSpec, ...] = (
    LineSpec("L1", mean_g=152.0, sigma_g=2.0),
    LineSpec("L2", mean_g=151.5, sigma_g=1.8, step_seq=tl.seq_of(12, 1, 16), step_sigma=1.2),
    LineSpec("L3", mean_g=154.0, sigma_g=2.2),
    LineSpec("L4", mean_g=152.0, sigma_g=2.0, drift_start_day=20, drift_sigma_per_day=0.05),
    LineSpec("L5", mean_g=41.0, sigma_g=1.6, sigma_step_day=40, sigma_factor=1.6),
    LineSpec("L6", mean_g=153.0, sigma_g=2.4, change_day=30, new_mean_g=151.5),
)

SPEC_BY_ID = {s.line_id: s for s in LINE_SPECS}

_ROUTINE_KINDS = ("film_roll", "film_roll", "product_flush")


def true_mean_sigma(spec: LineSpec) -> tuple[np.ndarray, np.ndarray]:
    """Per-subgroup true process mean and per-bag sigma for a line (length 3840 each)."""
    seq = np.arange(1, tl.SUBGROUPS_PER_LINE + 1)
    day_float = (seq - 1) / tl.SUBGROUPS_PER_DAY  # days elapsed since the start of day 1
    mean = np.full(seq.shape, spec.mean_g, dtype=float)
    sigma = np.full(seq.shape, spec.sigma_g, dtype=float)
    if spec.step_seq is not None:
        mean += np.where(seq >= spec.step_seq, spec.step_sigma * spec.sigma_g, 0.0)
    if spec.drift_start_day is not None:
        elapsed = np.maximum(0.0, day_float - (spec.drift_start_day - 1))
        mean += spec.drift_sigma_per_day * spec.sigma_g * elapsed
    if spec.sigma_step_day is not None:
        sigma = np.where(
            seq >= tl.seq_of(spec.sigma_step_day, 1, 0), sigma * spec.sigma_factor, sigma
        )
    if spec.change_day is not None and spec.new_mean_g is not None:
        mean = np.where(seq >= tl.seq_of(spec.change_day, 1, 0), spec.new_mean_g, mean)
    return mean, sigma


def _line_frame(spec: LineSpec, rng: np.random.Generator) -> pd.DataFrame:
    mean, sigma = true_mean_sigma(spec)
    bags = mean[:, None] + sigma[:, None] * rng.standard_normal(
        (tl.SUBGROUPS_PER_LINE, SUBGROUP_SIZE)
    )
    seq = np.arange(1, tl.SUBGROUPS_PER_LINE + 1)
    zero = seq - 1
    return pd.DataFrame(
        {
            "line_id": spec.line_id,
            "seq": seq,
            "day": zero // tl.SUBGROUPS_PER_DAY + 1,
            "shift": (zero % tl.SUBGROUPS_PER_DAY) // tl.SLOTS_PER_SHIFT + 1,
            "slot": zero % tl.SLOTS_PER_SHIFT,
            "mean_g": np.round(bags.mean(axis=1), 3),
            "range_g": np.round(bags.max(axis=1) - bags.min(axis=1), 3),
            "sd_g": np.round(bags.std(axis=1, ddof=1), 3),
        }
    )


def _changeovers(spec: LineSpec, rng: np.random.Generator) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    day = int(rng.integers(3, 8))
    while day <= tl.DAYS - 2:
        near_unlogged_step = spec.step_seq is not None and abs(day - 12) <= 1
        if not near_unlogged_step:
            kind = _ROUTINE_KINDS[int(rng.integers(0, len(_ROUTINE_KINDS)))]
            rows.append(
                {
                    "line_id": spec.line_id,
                    "day": day,
                    "shift": int(rng.integers(1, 3)),
                    "slot": int(rng.integers(0, tl.SLOTS_PER_SHIFT)),
                    "kind": kind,
                    "note": "routine changeover, no change to the process setting",
                }
            )
        day += int(rng.integers(6, 12))
    if spec.change_day is not None and spec.new_mean_g is not None:
        rows.append(
            {
                "line_id": spec.line_id,
                "day": spec.change_day,
                "shift": 1,
                "slot": 0,
                "kind": "process_change",
                "note": f"new fill target {spec.new_mean_g:.1f} g",
            }
        )
    return rows


def generate(seed: int = DEFAULT_SEED) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the subgroup summaries and the changeover log for all six lines."""
    children = np.random.SeedSequence(seed).spawn(len(LINE_SPECS))
    frames = []
    changes: list[dict[str, object]] = []
    for spec, child in zip(LINE_SPECS, children, strict=True):
        rng = np.random.default_rng(child)
        frames.append(_line_frame(spec, rng))
        changes.extend(_changeovers(spec, rng))
    subgroups = pd.concat(frames, ignore_index=True)
    changeovers = pd.DataFrame(changes, columns=CHANGEOVER_COLUMNS)
    changeovers = changeovers.sort_values(["line_id", "day", "shift", "slot"], kind="stable")
    return subgroups, changeovers.reset_index(drop=True)


def write_dataset(out_dir: str | Path, seed: int = DEFAULT_SEED) -> tuple[Path, Path]:
    """Write ``subgroups.csv`` and ``changeovers.csv`` into ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    subgroups, changeovers = generate(seed)
    sub_path = out / "subgroups.csv"
    chg_path = out / "changeovers.csv"
    subgroups.to_csv(sub_path, index=False, float_format="%.3f", lineterminator="\n")
    changeovers.to_csv(chg_path, index=False, lineterminator="\n")
    return sub_path, chg_path
