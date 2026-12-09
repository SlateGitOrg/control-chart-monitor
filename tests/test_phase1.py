import pandas as pd
import pytest

from control_chart_monitor.phase1 import line_period_limits, phase1_limits, process_periods

# 24 subgroups alternating 99 and 101 (grand mean 100) plus one outlier mean at index 6.
MEANS = [99.0 if i % 2 == 0 else 101.0 for i in range(25)]
MEANS[6] = 112.0
RANGES = [4.0] * 25


def test_outlier_is_removed_in_pass_one_and_limits_match_hand_values():
    lim = phase1_limits(MEANS, RANGES, n=5)
    # Pass 1: grand 100.48, Rbar 4 -> limits 100.48 +/- 0.577 x 4 exclude only 112.
    assert lim.removed == ((6,),)
    assert lim.passes == 2  # pass 2 finds nothing left to drop
    assert lim.retained == 24
    # Hand-computed from the 24 retained subgroups: grand mean 100, mean range 4.
    assert lim.grand_mean == pytest.approx(100.0)
    assert lim.mean_range == pytest.approx(4.0)
    assert lim.xbar_ucl == pytest.approx(100.0 + 0.577 * 4.0)  # 102.308
    assert lim.xbar_lcl == pytest.approx(100.0 - 0.577 * 4.0)  # 97.692
    assert lim.r_ucl == pytest.approx(2.114 * 4.0)  # 8.456
    assert lim.r_lcl == 0.0
    assert lim.sigma_hat == pytest.approx(4.0 / 2.326)


def test_clean_baseline_is_stable_after_one_pass():
    clean = [99.0 if i % 2 == 0 else 101.0 for i in range(25)]
    lim = phase1_limits(clean, RANGES)
    assert lim.removed == ()
    assert lim.passes == 1
    assert lim.retained == 25


def test_range_outlier_is_dropped():
    ranges = [4.0] * 25
    ranges[3] = 20.0  # Rbar 4.64, R UCL 9.81
    means = [99.0 if i % 2 == 0 else 101.0 for i in range(25)]
    lim = phase1_limits(means, ranges)
    assert lim.removed == ((3,),)
    assert lim.mean_range == pytest.approx(4.0)


def test_max_passes_caps_the_iteration_and_still_freezes_on_the_cleaned_set():
    lim = phase1_limits(MEANS, RANGES, max_passes=1)
    assert lim.passes == 1
    assert lim.removed == ((6,),)
    assert lim.xbar_ucl == pytest.approx(102.308)


def test_sigma_xbar_is_one_third_of_the_half_width():
    lim = phase1_limits(MEANS, RANGES)
    assert lim.sigma_xbar == pytest.approx(0.577 * 4.0 / 3.0)


def test_rejects_mismatched_or_tiny_input():
    with pytest.raises(ValueError):
        phase1_limits([1.0, 2.0], [1.0, 2.0])
    with pytest.raises(ValueError):
        phase1_limits([1.0, 2.0, 3.0], [1.0, 2.0])


def test_only_process_changes_start_a_period():
    chg = pd.DataFrame(
        [
            {"line_id": "L9", "day": 5, "shift": 1, "slot": 0, "kind": "film_roll", "note": ""},
            {
                "line_id": "L9",
                "day": 30,
                "shift": 1,
                "slot": 0,
                "kind": "process_change",
                "note": "",
            },
            {
                "line_id": "L8",
                "day": 9,
                "shift": 2,
                "slot": 3,
                "kind": "process_change",
                "note": "",
            },
        ]
    )
    assert process_periods(chg, "L9", total=3840) == [(1, 1856), (1857, 3840)]
    start = 8 * 64 + 32 + 3 + 1  # day 9, shift 2, slot 3
    assert process_periods(chg, "L8", total=3840) == [(1, start - 1), (start, 3840)]


def test_every_line_has_one_period_except_l6(analysis):
    periods, _, _ = analysis
    assert {lid: len(p) for lid, p in periods.items()} == {
        "L1": 1,
        "L2": 1,
        "L3": 1,
        "L4": 1,
        "L5": 1,
        "L6": 2,
    }
    l6 = periods["L6"]
    assert (l6[0].start_seq, l6[0].end_seq) == (1, 1856)
    assert (l6[1].start_seq, l6[1].end_seq) == (1857, 3840)
    assert l6[1].baseline_end_seq == 1857 + 25 - 1


def test_l6_limits_are_recomputed_for_the_new_target(analysis):
    l6 = analysis[0]["L6"]
    assert l6[0].limits.grand_mean > 152.5  # old target 153.0
    assert 150.5 < l6[1].limits.grand_mean < 152.5  # new target 151.5


def test_limits_from_dataset_are_close_to_the_true_process(analysis):
    periods, _, _ = analysis
    # Truth: L1 mean 152.0 g, per-bag sigma 2.0 g; a 25-subgroup baseline is within ~15%.
    lim = periods["L1"][0].limits
    assert lim.grand_mean == pytest.approx(152.0, abs=0.8)
    assert lim.sigma_hat == pytest.approx(2.0, rel=0.15)


def test_period_limits_function_matches_manual_baseline(dataset):
    sub, chg = dataset.subgroups(), dataset.changeovers()
    first = line_period_limits(sub, chg, "L3")[0]
    base = sub[(sub["line_id"] == "L3") & (sub["seq"] <= 25)]
    manual = phase1_limits(base["mean_g"].to_numpy(), base["range_g"].to_numpy())
    assert first.limits == manual
