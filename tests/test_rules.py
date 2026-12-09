import pytest

from control_chart_monitor.rules import XbarRules, parse_rule_set, r_chart_signal, zone_of


def run(values, rules):
    engine = XbarRules(0.0, 1.0, rules)
    return [[f.rule for f in engine.step(v)] for v in values]


def first_fire(values, rules):
    for i, fired in enumerate(run(values, rules)):
        if fired:
            return i, fired
    return None


def test_rule_1_fires_on_a_point_beyond_three_sigma():
    assert first_fire([0.1, -0.2, 2.9, 3.4], (1,)) == (3, [1])
    assert first_fire([0.1, -3.2], (1,)) == (1, [1])


def test_rule_1_does_not_fire_at_exactly_three_sigma():
    assert first_fire([3.0, -3.0], (1,)) is None


def test_rule_2_two_of_three_beyond_two_sigma_same_side():
    assert first_fire([0.1, 2.5, 0.2, 2.6], (2,)) == (3, [2])
    # Opposite sides do not count.
    assert first_fire([2.5, 0.0, -2.6, 0.0], (2,)) is None


def test_rule_3_four_of_five_beyond_one_sigma_same_side():
    assert first_fire([1.5, 1.5, 0.2, 1.5, 1.5], (3,)) == (4, [3])
    assert first_fire([1.5, 1.5, 0.2, 1.5, -1.5], (3,)) is None


def test_rule_4_eight_consecutive_on_one_side():
    assert first_fire([0.3] * 8, (4,)) == (7, [4])
    assert first_fire([-0.3] * 7 + [0.3] + [-0.3] * 7, (4,)) is None


def test_nothing_fires_on_alternating_half_sigma():
    values = [0.5 if i % 2 == 0 else -0.5 for i in range(200)]
    assert first_fire(values, (1, 2, 3, 4)) is None


def test_counters_restart_after_a_signal():
    fired = run([0.3] * 16, (4,))
    assert [i for i, f in enumerate(fired) if f] == [7, 15]


def test_history_is_cleared_for_every_rule_after_any_signal():
    # The 3.5 sigma point fires rules 1 and 2 (with the 2.5 before it) and wipes the history, so
    # the 2.5 that follows is the first point of a fresh window, not "2 of 3".
    fired = run([2.5, 3.5, 2.5], (1, 2))
    assert fired == [[], [1, 2], []]


def test_several_rules_can_fire_on_one_point_and_zone_is_recorded():
    engine = XbarRules(0.0, 1.0)
    engine.step(2.5)
    fired = engine.step(3.5)
    assert sorted(f.rule for f in fired) == [1, 2]
    assert {f.zone for f in fired} == {"beyond-upper"}


def test_non_zero_centre_and_scale():
    engine = XbarRules(100.0, 2.0, (1,))
    assert engine.step(105.9) == []
    assert [f.rule for f in engine.step(106.1)] == [1]


@pytest.mark.parametrize(
    ("z", "zone"),
    [
        (0.4, "C-upper"),
        (-0.4, "C-lower"),
        (1.5, "B-upper"),
        (-2.5, "A-lower"),
        (3.2, "beyond-upper"),
        (-3.2, "beyond-lower"),
    ],
)
def test_zone_labels(z, zone):
    assert zone_of(z) == zone


def test_r_chart_rule_one():
    assert r_chart_signal(9.0, 0.0, 8.5) == "beyond-upper"
    assert r_chart_signal(0.5, 1.0, 8.5) == "beyond-lower"
    assert r_chart_signal(4.0, 0.0, 8.5) is None


def test_parse_rule_set():
    assert parse_rule_set("4, 1,1") == (1, 4)
    with pytest.raises(ValueError):
        parse_rule_set("1,5")
    with pytest.raises(ValueError):
        XbarRules(0.0, 0.0)
