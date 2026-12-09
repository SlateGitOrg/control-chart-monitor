import math

import pytest

from control_chart_monitor.constants import SUBGROUP_SIZES, constants_for


def test_constants_for_subgroup_of_five():
    c = constants_for(5)
    assert (c.A2, c.D3, c.D4, c.d2) == (0.577, 0.0, 2.114, 2.326)


def test_all_sizes_two_to_ten_present():
    assert SUBGROUP_SIZES == tuple(range(2, 11))


@pytest.mark.parametrize("n", range(2, 11))
def test_a2_is_consistent_with_d2(n):
    c = constants_for(n)
    assert c.A2 == pytest.approx(3.0 / (c.d2 * math.sqrt(n)), abs=0.002)


def test_r_chart_lower_constant_is_zero_below_seven():
    assert all(constants_for(n).D3 == 0.0 for n in range(2, 7))
    assert all(constants_for(n).D3 > 0.0 for n in range(7, 11))


@pytest.mark.parametrize("n", [1, 11, 0])
def test_unsupported_size_raises(n):
    with pytest.raises(ValueError, match="between 2 and 10"):
        constants_for(n)
