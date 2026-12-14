from __future__ import annotations

from datetime import date

import pytest

from apartment_booking.domain import BookingStatus
from apartment_booking.errors import ConflictError, NotFoundError, ValidationError
from apartment_booking.service import BookingService


def test_create_and_list_booking(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )

    assert booking.id == 1
    assert booking.apartment_id == apartment.id
    assert booking.apartment_name == "Sunny Loft"
    assert booking.start_date == date(2026, 7, 1)
    assert booking.end_date == date(2026, 7, 10)
    assert booking.status is BookingStatus.ACTIVE

    assert service.list_bookings() == [booking]


def test_create_booking_for_unknown_apartment(
    service: BookingService,
) -> None:
    with pytest.raises(NotFoundError):
        service.create_booking(999, date(2026, 7, 1), date(2026, 7, 10))


def test_create_booking_rejects_invalid_range(
    service: BookingService,
) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    with pytest.raises(ValidationError):
        service.create_booking(
            apartment.id, date(2026, 7, 10), date(2026, 7, 1)
        )


def test_overlapping_booking_is_rejected(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.create_booking(apartment.id, date(2026, 7, 1), date(2026, 7, 10))

    with pytest.raises(ConflictError, match="already booked"):
        service.create_booking(
            apartment.id, date(2026, 7, 9), date(2026, 7, 12)
        )


def test_adjacent_bookings_are_allowed(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    first = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    second = service.create_booking(
        apartment.id, date(2026, 7, 10), date(2026, 7, 15)
    )

    assert [b.id for b in service.list_bookings()] == [first.id, second.id]


def test_same_dates_on_different_apartments_are_allowed(
    service: BookingService,
) -> None:
    first = service.add_apartment("Sunny Loft", "Via Roma 1")
    second = service.add_apartment("Mountain View", "Via Dolomiti 7")

    service.create_booking(first.id, date(2026, 7, 1), date(2026, 7, 10))
    service.create_booking(second.id, date(2026, 7, 1), date(2026, 7, 10))
    assert len(service.list_bookings()) == 2


def test_change_booking_dates(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )

    changed = service.change_booking(
        booking.id, start=date(2026, 7, 2), end=date(2026, 7, 9)
    )
    assert changed.start_date == date(2026, 7, 2)
    assert changed.end_date == date(2026, 7, 9)

    changed = service.change_booking(booking.id, end=date(2026, 7, 12))
    assert changed.start_date == date(2026, 7, 2)
    assert changed.end_date == date(2026, 7, 12)


def test_change_booking_requires_a_date(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    with pytest.raises(ValidationError):
        service.change_booking(booking.id)


def test_change_booking_rejects_overlap(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    first = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    service.create_booking(apartment.id, date(2026, 7, 10), date(2026, 7, 15))

    with pytest.raises(ConflictError):
        service.change_booking(
            first.id, start=date(2026, 7, 5), end=date(2026, 7, 12)
        )


def test_change_unknown_booking(service: BookingService) -> None:
    with pytest.raises(NotFoundError):
        service.change_booking(999, start=date(2026, 7, 1))


def test_cancel_booking(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )

    cancelled = service.cancel_booking(booking.id)
    assert cancelled.status is BookingStatus.CANCELLED

    with pytest.raises(ConflictError, match="already cancelled"):
        service.cancel_booking(booking.id)

    with pytest.raises(ConflictError, match="cancelled"):
        service.change_booking(booking.id, end=date(2026, 7, 11))


def test_cancel_unknown_booking(service: BookingService) -> None:
    with pytest.raises(NotFoundError):
        service.cancel_booking(999)


def test_booking_list_filters(service: BookingService) -> None:
    first = service.add_apartment("Sunny Loft", "Via Roma 1")
    second = service.add_apartment("Mountain View", "Via Dolomiti 7")
    service.create_booking(first.id, date(2026, 7, 1), date(2026, 7, 10))
    cancelled = service.create_booking(
        second.id, date(2026, 8, 1), date(2026, 8, 10)
    )
    service.cancel_booking(cancelled.id)

    assert len(service.list_bookings()) == 2
    assert len(service.list_bookings(status="active")) == 1
    assert len(service.list_bookings(status="cancelled")) == 1
    assert len(service.list_bookings(apartment_id=first.id)) == 1

    with pytest.raises(ValidationError, match="Invalid status"):
        service.list_bookings(status="maybe")

    with pytest.raises(NotFoundError):
        service.list_bookings(apartment_id=999)


def test_bookings_of_removed_apartment_remain_listable(
    service: BookingService,
) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    service.cancel_booking(booking.id)
    service.remove_apartment(apartment.id)

    assert len(service.list_bookings(apartment_id=apartment.id)) == 1
