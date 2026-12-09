import pandas as pd
import pytest

from control_chart_monitor.generate import LINE_SPECS, generate, true_mean_sigma
from control_chart_monitor.timeline import SUBGROUPS_PER_LINE, seq_of


def test_shape_is_six_lines_by_3840_subgroups(dataset):
    sub = dataset.subgroups()
    assert len(sub) == 6 * 3840 == 23040
    assert sub.groupby("line_id").size().eq(SUBGROUPS_PER_LINE).all()
    assert sub["day"].min() == 1 and sub["day"].max() == 60


def test_generation_is_deterministic_and_seed_sensitive():
    a, ca = generate(11)
    b, cb = generate(11)
    c, _ = generate(12)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(ca, cb)
    assert not a["mean_g"].equals(c["mean_g"])


def test_summaries_are_internally_consistent(dataset):
    sub = dataset.subgroups()
    assert (sub["range_g"] > 0).all()
    # For five values the standard deviation is between range/ (2 sqrt(5)) and range / sqrt(2).
    assert (sub["sd_g"] <= sub["range_g"]).all()
    assert (sub["sd_g"] >= sub["range_g"] / 4.5).all()


def test_ground_truth_schedule_of_the_planted_patterns():
    specs = {s.line_id: s for s in LINE_SPECS}
    l2_mean, _ = true_mean_sigma(specs["L2"])
    step_seq = seq_of(12, 1, 16)
    assert l2_mean[step_seq - 2] == pytest.approx(151.5)
    assert l2_mean[step_seq - 1] == pytest.approx(151.5 + 1.2 * 1.8)
    l4_mean, _ = true_mean_sigma(specs["L4"])
    assert l4_mean[seq_of(19, 2, 31) - 1] == pytest.approx(152.0)
    # Ten days into the drift: +0.05 sigma per day x 2.0 g.
    assert l4_mean[seq_of(30, 1, 0) - 1] == pytest.approx(152.0 + 0.05 * 2.0 * 10.0)
    _, l5_sigma = true_mean_sigma(specs["L5"])
    assert l5_sigma[seq_of(39, 2, 31) - 1] == pytest.approx(1.6)
    assert l5_sigma[seq_of(40, 1, 0) - 1] == pytest.approx(2.56)
    l6_mean, _ = true_mean_sigma(specs["L6"])
    assert (l6_mean[seq_of(29, 2, 31) - 1], l6_mean[seq_of(30, 1, 0) - 1]) == (153.0, 151.5)


def test_changeover_log_marks_only_l6_day_30_as_a_process_change(dataset):
    chg = dataset.changeovers()
    process = chg[chg["kind"] == "process_change"]
    assert process[["line_id", "day", "shift", "slot"]].values.tolist() == [["L6", 30, 1, 0]]
    assert set(chg["kind"]) == {"film_roll", "product_flush", "process_change"}


def test_the_l2_step_is_not_in_the_changeover_log(dataset):
    chg = dataset.changeovers()
    l2 = chg[(chg["line_id"] == "L2") & (chg["day"].between(11, 13))]
    assert l2.empty


def test_observed_means_follow_the_truth(dataset):
    sub = dataset.subgroups()
    l3 = sub[sub["line_id"] == "L3"]["mean_g"]
    assert l3.mean() == pytest.approx(154.0, abs=0.1)
    l2 = sub[sub["line_id"] == "L2"]
    before = l2[l2["seq"] < seq_of(12, 1, 16)]["mean_g"].mean()
    after = l2[l2["seq"] >= seq_of(12, 1, 16)]["mean_g"].mean()
    assert after - before == pytest.approx(1.2 * 1.8, abs=0.15)


def test_dataset_reports_a_helpful_error_when_missing(tmp_path):
    from control_chart_monitor.store import open_dataset

    with pytest.raises(FileNotFoundError, match="control-chart-monitor generate"):
        open_dataset(tmp_path)
