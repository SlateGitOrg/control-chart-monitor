"""Calendar of the plant: production days, shifts and 15-minute sampling slots."""

from __future__ import annotations

from datetime import date, timedelta

START_DATE = date(2026, 1, 5)  # a Monday; day 1 of the data set
DAYS = 60
SHIFTS = 2
SLOTS_PER_SHIFT = 32
SUBGROUPS_PER_DAY = SHIFTS * SLOTS_PER_SHIFT
SUBGROUPS_PER_LINE = DAYS * SUBGROUPS_PER_DAY
SLOT_MINUTES = 15
SHIFT_START_HOUR = {1: 6, 2: 14}


def seq_of(day: int, shift: int, slot: int) -> int:
    """1-based position of a sampling slot within a line's record."""
    return (day - 1) * SUBGROUPS_PER_DAY + (shift - 1) * SLOTS_PER_SHIFT + slot + 1


def day_of_seq(seq: int) -> int:
    return (seq - 1) // SUBGROUPS_PER_DAY + 1


def date_of_day(day: int) -> date:
    return START_DATE + timedelta(days=day - 1)


def date_key(day: int) -> int:
    d = date_of_day(day)
    return d.year * 10000 + d.month * 100 + d.day


def clock_of(shift: int, slot: int) -> str:
    minutes = SHIFT_START_HOUR[shift] * 60 + slot * SLOT_MINUTES
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
