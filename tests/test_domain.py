from __future__ import annotations

from datetime import date

import pytest

from apartment_booking.domain import DateRange, parse_iso_date
from apartment_booking.errors import ValidationError


def test_half_open_ranges_can_touch() -> None:
    first = DateRange(date(2026, 7, 1), date(2026, 7, 10))
    second = DateRange(date(2026, 7, 10), date(2026, 7, 15))
    assert not first.overlaps(second)
    assert not second.overlaps(first)


def test_single_night_overlap_is_detected() -> None:
    first = DateRange(date(2026, 7, 1), date(2026, 7, 10))
    second = DateRange(date(2026, 7, 9), date(2026, 7, 11))
    assert first.overlaps(second)
    assert second.overlaps(first)


def test_contained_range_overlaps() -> None:
    outer = DateRange(date(2026, 7, 1), date(2026, 7, 31))
    inner = DateRange(date(2026, 7, 10), date(2026, 7, 12))
    assert outer.overlaps(inner)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 7, 10), date(2026, 7, 10)),
        (date(2026, 7, 11), date(2026, 7, 10)),
    ],
)
def test_empty_or_reversed_range_is_rejected(start: date, end: date) -> None:
    with pytest.raises(ValidationError):
        DateRange(start, end)


def test_parse_iso_date_accepts_strict_iso_date() -> None:
    assert parse_iso_date("2026-07-01", "--from") == date(2026, 7, 1)


@pytest.mark.parametrize(
    "value",
    ["01.07.2026", "2026-7-1", "2026-13-01", "not-a-date", ""],
)
def test_parse_iso_date_rejects_non_iso_values(value: str) -> None:
    with pytest.raises(ValidationError):
        parse_iso_date(value, "--from")
