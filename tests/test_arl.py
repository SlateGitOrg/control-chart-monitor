import numpy as np
import pytest

from control_chart_monitor.arl import (
    ArlResult,
    rule1_arl,
    signals_sequential,
    signals_vectorised,
    simulate_arl,
)

SEED = 5


def test_closed_form_rule_1():
    assert rule1_arl(0.0) == pytest.approx(370.4, abs=0.05)
    assert rule1_arl(1.0) == pytest.approx(43.89, abs=0.01)
    assert rule1_arl(2.0) == pytest.approx(6.30, abs=0.01)
    assert rule1_arl(3.0) == pytest.approx(2.00, abs=0.01)


def test_rule_1_in_control_arl_matches_theory():
    res = simulate_arl((1,), 0.0, 200_000, SEED)
    assert 330 <= res.arl <= 415


def test_combined_western_electric_rules_in_control_arl():
    res = simulate_arl((1, 2, 3, 4), 0.0, 200_000, SEED)
    assert 75 <= res.arl <= 110
    assert res.arl == pytest.approx(91.75, rel=0.08)  # published combined figure


def test_rule_1_one_standard_error_shift():
    res = simulate_arl((1,), 1.0, 200_000, SEED)
    assert 38 <= res.arl <= 50


def test_rule_1_two_standard_error_shift_matches_closed_form():
    res = simulate_arl((1,), 2.0, 200_000, SEED)
    assert res.arl == pytest.approx(rule1_arl(2.0), rel=0.05)


def test_run_rules_detect_a_small_shift_faster_than_rule_1_alone():
    alone = simulate_arl((1,), 1.0, 100_000, SEED).arl
    combined = simulate_arl((1, 2, 3, 4), 1.0, 100_000, SEED).arl
    assert combined < alone / 3


@pytest.mark.parametrize("shift", [0.0, 0.8, 1.5])
@pytest.mark.parametrize("rules", [(1,), (2,), (3,), (4,), (1, 2, 3, 4)])
def test_vectorised_engine_equals_the_sequential_rule_engine(rules, shift):
    z = np.random.default_rng(3).standard_normal((120, 12)) + shift
    assert signals_vectorised(z, rules) == signals_sequential(z, rules)


def test_simulation_is_seeded():
    a = simulate_arl((1, 2), 0.5, 20_000, 9)
    b = simulate_arl((1, 2), 0.5, 20_000, 9)
    c = simulate_arl((1, 2), 0.5, 20_000, 10)
    assert a == b
    assert a.signals != c.signals


def test_no_signals_means_infinite_arl():
    assert signals_vectorised(np.zeros((50, 4)), (1, 2, 3)) == 0
    assert ArlResult((1,), 0.0, 200, 0).arl == float("inf")
