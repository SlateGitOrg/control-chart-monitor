import pytest
from scipy.stats import norm

from control_chart_monitor.config import tolerable_negative_error
from control_chart_monitor.target import legal_target, line_targets, parse_day_range, resolve_window


@pytest.mark.parametrize(
    ("nominal", "tne"),
    [
        (5, 0.45),
        (40, 3.6),
        (50, 4.5),
        (75, 4.5),
        (100, 4.5),
        (150, 6.75),
        (200, 9.0),
        (250, 9.0),
        (300, 9.0),
        (400, 12.0),
    ],
)
def test_default_tne_bands(rules, nominal, tne):
    assert tolerable_negative_error(nominal, rules.bands) == pytest.approx(tne)


def test_tne_outside_all_bands_raises(rules):
    with pytest.raises(ValueError, match="no tolerable"):
        tolerable_negative_error(600, rules.bands)


def test_legal_target_formula_by_hand():
    # 150 g: TNE 6.75, T1 143.25, T2 136.5. sigma 2.2: T1 + 1.96 s = 147.56, T2 + 3.72 s = 144.7.
    target, binding = legal_target(150.0, 6.75, 2.2, 0.025, 0.0001)
    assert (target, binding) == (150.0, "nominal")
    # A large sigma makes T2 bind: 136.5 + 3.719 x 5 = 155.09
    target, binding = legal_target(150.0, 6.75, 5.0, 0.025, 0.0001)
    assert binding == "T2"
    assert target == pytest.approx(136.5 + norm.ppf(0.9999) * 5.0)
    # sigma 3.6: T1 + 1.96 s = 150.31 beats nominal 150 and T2 + 3.719 s = 149.89.
    target, binding = legal_target(150.0, 6.75, 3.6, 0.025, 0.0001)
    assert binding == "T1"
    assert target == pytest.approx(143.25 + norm.ppf(0.975) * 3.6)


def test_l3_target_is_the_nominal_and_saving_is_gap_x_packs_x_cost(dataset, rules):
    rows = {t.line_id: t for t in line_targets(dataset, rules, 51, 60)}
    l3 = rows["L3"]
    sigma = l3.sigma_hat
    hand = max(150.0, 143.25 + 1.96 * sigma, 136.5 + 3.72 * sigma)
    assert hand == 150.0
    assert l3.legal_target == pytest.approx(hand, abs=0.01)
    sub = dataset.subgroups("L3")
    mean = sub[sub["day"].between(51, 60)]["mean_g"].mean()
    line = rules.lines["L3"]
    expected = (
        (mean - 150.0) * line.packs_per_minute * 60 * line.run_hours_per_year * line.cost_per_gram
    )
    assert l3.annual_saving == pytest.approx(expected, rel=0.01)
    assert l3.current_mean - l3.legal_target == pytest.approx(4.0, abs=0.1)


def test_l5_target_is_40_before_the_sigma_rise_and_above_41_5_after(dataset, rules):
    early = {t.line_id: t for t in line_targets(dataset, rules, 1, 39)}["L5"]
    late = {t.line_id: t for t in line_targets(dataset, rules, 51, 60)}["L5"]
    assert early.legal_target == pytest.approx(40.0)
    assert early.binding == "nominal"
    assert late.legal_target > 41.5
    assert late.binding == "T2"
    assert late.sigma_hat == pytest.approx(2.56, rel=0.05)


def test_sigma_hat_is_mean_range_over_d2(dataset, rules):
    t = {t.line_id: t for t in line_targets(dataset, rules, 51, 60)}["L1"]
    assert t.sigma_hat == pytest.approx(t.mean_range / 2.326)
    assert t.sigma_hat == pytest.approx(2.0, rel=0.05)


def test_under_target_line_has_negative_saving_and_high_share_below_t1(dataset, rules):
    l5 = {t.line_id: t for t in line_targets(dataset, rules, 51, 60)}["L5"]
    assert l5.gap_g < 0
    assert l5.annual_saving < 0
    assert l5.share_below_t1 > rules.max_share_below_t1


def test_share_below_t1_uses_the_normal_model(dataset, rules):
    t = {t.line_id: t for t in line_targets(dataset, rules, 51, 60)}["L5"]
    assert t.share_below_t1 == pytest.approx(norm.cdf((t.t1_g - t.current_mean) / t.sigma_hat))


def test_window_resolution(dataset):
    assert resolve_window(dataset, None) == (51, 60)
    assert resolve_window(dataset, None, last=3) == (58, 60)
    assert resolve_window(dataset, "1-39") == (1, 39)
    assert parse_day_range("7") == (7, 7)
    for bad in ("0-5", "9-3", "a-b", "1-2-3"):
        with pytest.raises(ValueError):
            parse_day_range(bad)


def test_packrules_file_loads_expected_lines(rules):
    assert list(rules.lines) == ["L1", "L2", "L3", "L4", "L5", "L6"]
    assert rules.product_of("L5").nominal_g == 40
    assert rules.lines["L1"].packs_per_year == pytest.approx(72 * 60 * 5400)
    assert rules.subgroup_size == 5
    assert rules.max_share_below_t1 == 0.025
