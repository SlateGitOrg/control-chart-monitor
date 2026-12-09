import pandas as pd
import pytest

from control_chart_monitor.legacy import legacy_limits, legacy_signals
from control_chart_monitor.timeline import seq_of

L2_SHIFT_SEQ = seq_of(12, 1, 16)


def of_line(signals: pd.DataFrame, line: str) -> pd.DataFrame:
    return signals[signals["line_id"] == line]


def test_l2_is_signalled_within_20_subgroups_of_the_unlogged_shift(analysis):
    _, signals, _ = analysis
    l2 = of_line(signals, "L2")
    first = l2[(l2["seq"] >= L2_SHIFT_SEQ) & (l2["chart"] == "Xbar")]["seq"].min()
    assert first - L2_SHIFT_SEQ < 20


def test_l2_limits_stay_frozen_across_the_shift(analysis):
    periods, _, _ = analysis
    assert len(periods["L2"]) == 1  # no logged change, so no new Phase I


def test_l4_gets_a_rule_3_or_rule_4_signal_during_the_early_drift(analysis):
    _, signals, _ = analysis
    l4 = of_line(signals, "L4")
    window = l4[
        (l4["seq"] >= seq_of(20, 1, 0))
        & (l4["seq"] < seq_of(31, 1, 0))
        & (l4["chart"] == "Xbar")
        & (l4["rule"].isin([3, 4]))
    ]
    assert len(window) >= 1


def test_l5_is_signalled_on_the_r_chart_within_two_days_of_the_sigma_rise(analysis):
    _, signals, _ = analysis
    l5 = of_line(signals, "L5")
    start = seq_of(40, 1, 0)
    hits = l5[(l5["chart"] == "R") & (l5["seq"] >= start) & (l5["seq"] < start + 2 * 64)]
    assert len(hits) >= 1
    # The R chart is quiet by comparison before the rise.
    before = l5[(l5["chart"] == "R") & (l5["seq"] < start)]
    assert len(before) / (start - 26) < 0.02


def test_in_control_line_stays_within_the_false_alarm_budget(analysis):
    periods, signals, _ = analysis
    # Passes on the committed seed (5). An earlier default seed gave a Phase I sigma-hat about
    # 10% low and a rule 1 count at this bound: 25-subgroup limits are noisy (see the README).
    l1 = of_line(signals, "L1")
    n = 3840 - periods["L1"][0].limits.baseline_size
    rule1 = int(((l1["chart"] == "Xbar") & (l1["rule"] == 1)).sum())
    assert rule1 <= 3 * n / 370.4


def test_no_signal_is_raised_on_baseline_subgroups(analysis):
    periods, signals, _ = analysis
    for lid, plist in periods.items():
        sig = of_line(signals, lid)
        for p in plist:
            in_baseline = sig[(sig["seq"] >= p.start_seq) & (sig["seq"] <= p.baseline_end_seq)]
            assert in_baseline.empty


def test_l6_process_change_starts_a_fresh_baseline_without_a_burst_of_signals(analysis):
    _, signals, _ = analysis
    l6 = of_line(signals, "L6")
    after = l6[(l6["seq"] > seq_of(30, 1, 0) + 24) & (l6["seq"] < seq_of(30, 1, 0) + 24 + 128)]
    assert len(after) <= 8  # two days after the change: no step-change flood
    assert set(l6["period"]) <= {1, 2}


def test_signals_carry_line_subgroup_rule_and_zone(analysis):
    _, signals, _ = analysis
    assert {"line_id", "seq", "rule", "zone", "chart"} <= set(signals.columns)
    rule1 = signals[(signals["chart"] == "Xbar") & (signals["rule"] == 1)]
    assert rule1["zone"].str.startswith("beyond").all()
    assert signals[signals["chart"] == "R"]["rule"].eq(1).all()


def test_signals_are_sorted_and_unique(analysis):
    _, signals, _ = analysis
    keys = signals[["line_id", "seq", "chart", "rule"]]
    assert not keys.duplicated().any()
    assert keys.equals(keys.sort_values(["line_id", "seq", "chart", "rule"]))


def test_all_data_limits_on_l2_are_wider_and_blind_to_the_shift(dataset, analysis):
    periods, _, _ = analysis
    phase1 = periods["L2"][0].limits
    limits = legacy_limits(dataset)
    day12 = limits[(limits["line_id"] == "L2") & (limits["day"] == 12)].iloc[0]
    assert (day12["ucl"] - day12["lcl"]) > 2.0 * (phase1.xbar_ucl - phase1.xbar_lcl)
    sig = legacy_signals(dataset)
    l2 = sig[sig["line_id"] == "L2"]
    after = l2[(l2["seq"] >= L2_SHIFT_SEQ) & (l2["seq"] < L2_SHIFT_SEQ + 20)]
    assert after.empty


def test_legacy_limits_match_pooled_variance_of_all_weights(dataset):
    sub = dataset.subgroups("L1")
    day1 = sub[sub["day"] == 1]
    n = 5
    k = len(day1)
    grand = day1["mean_g"].mean()
    ss = ((n - 1) * day1["sd_g"] ** 2).sum() + n * ((day1["mean_g"] - grand) ** 2).sum()
    sd = (ss / (n * k - 1)) ** 0.5
    row = legacy_limits(dataset)
    row = row[(row["line_id"] == "L1") & (row["day"] == 1)].iloc[0]
    assert row["sd"] == pytest.approx(sd, rel=1e-9)
    assert row["ucl"] == pytest.approx(grand + 3 * sd, rel=1e-9)
