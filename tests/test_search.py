from __future__ import annotations

from datetime import date

import pytest

from apartment_booking.errors import ValidationError
from apartment_booking.service import BookingService


def test_search_returns_all_active_apartments_when_free(
    service: BookingService,
) -> None:
    first = service.add_apartment("Sunny Loft", "Via Roma 1")
    second = service.add_apartment("Mountain View", "Via Dolomiti 7")

    available = service.search_apartments(date(2026, 7, 1), date(2026, 7, 10))
    assert {apartment.id for apartment in available} == {first.id, second.id}


@pytest.mark.parametrize(
    ("booking_start", "booking_end"),
    [
        (date(2026, 7, 4), date(2026, 7, 6)),   # contained
        (date(2026, 6, 28), date(2026, 7, 2)),  # overlaps start
        (date(2026, 7, 9), date(2026, 7, 14)),   # overlaps end
        (date(2026, 6, 1), date(2026, 8, 1)),    # covers search range
    ],
)
def test_search_excludes_booked_apartments(
    service: BookingService, booking_start: date, booking_end: date
) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.create_booking(apartment.id, booking_start, booking_end)

    assert (
        service.search_apartments(date(2026, 7, 1), date(2026, 7, 10)) == []
    )


def test_search_allows_adjacent_booking(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.create_booking(apartment.id, date(2026, 7, 10), date(2026, 7, 15))

    available = service.search_apartments(date(2026, 7, 1), date(2026, 7, 10))
    assert [a.id for a in available] == [apartment.id]


def test_search_ignores_cancelled_bookings(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    service.cancel_booking(booking.id)

    available = service.search_apartments(date(2026, 7, 1), date(2026, 7, 10))
    assert [a.id for a in available] == [apartment.id]


def test_search_ignores_removed_apartments(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.remove_apartment(apartment.id)

    assert (
        service.search_apartments(date(2026, 7, 1), date(2026, 7, 10)) == []
    )


def test_search_rejects_invalid_range(service: BookingService) -> None:
    with pytest.raises(ValidationError):
        service.search_apartments(date(2026, 7, 10), date(2026, 7, 1))
