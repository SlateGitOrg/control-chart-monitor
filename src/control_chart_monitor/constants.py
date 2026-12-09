"""Control-chart constants for subgroup sizes 2-10 (standard SPC tables)."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["ChartConstants", "constants_for", "SUBGROUP_SIZES"]


@dataclass(frozen=True)
class ChartConstants:
    """A2 scales the mean range into X-bar limits, D3 and D4 into R limits, d2 gives sigma."""

    n: int
    A2: float
    D3: float
    D4: float
    d2: float


# n: (A2, D3, D4, d2)
_TABLE: dict[int, tuple[float, float, float, float]] = {
    2: (1.880, 0.000, 3.267, 1.128),
    3: (1.023, 0.000, 2.574, 1.693),
    4: (0.729, 0.000, 2.282, 2.059),
    5: (0.577, 0.000, 2.114, 2.326),
    6: (0.483, 0.000, 2.004, 2.534),
    7: (0.419, 0.076, 1.924, 2.704),
    8: (0.373, 0.136, 1.864, 2.847),
    9: (0.337, 0.184, 1.816, 2.970),
    10: (0.308, 0.223, 1.777, 3.078),
}

SUBGROUP_SIZES = tuple(sorted(_TABLE))


def constants_for(n: int) -> ChartConstants:
    """Return the constants for subgroup size ``n`` or raise ``ValueError``."""
    try:
        a2, d3, d4, d2 = _TABLE[n]
    except KeyError:
        raise ValueError(f"subgroup size must be between 2 and 10, got {n}") from None
    return ChartConstants(n=n, A2=a2, D3=d3, D4=d4, d2=d2)
