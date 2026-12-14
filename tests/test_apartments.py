from __future__ import annotations

from datetime import date

import pytest

from apartment_booking.errors import ConflictError, NotFoundError, ValidationError
from apartment_booking.service import BookingService


def test_add_and_list_apartments(service: BookingService) -> None:
    first = service.add_apartment("Sunny Loft", "Via Roma 1")
    second = service.add_apartment("Mountain View", "Via Dolomiti 7")

    assert [a.id for a in service.list_apartments()] == [first.id, second.id]
    assert first.name == "Sunny Loft"
    assert first.address == "Via Roma 1"


def test_add_trims_whitespace(service: BookingService) -> None:
    apartment = service.add_apartment("  Sunny Loft  ", "  Via Roma 1  ")
    assert apartment.name == "Sunny Loft"
    assert apartment.address == "Via Roma 1"


@pytest.mark.parametrize(
    ("name", "address", "message"),
    [
        ("", "Via Roma 1", "name"),
        ("   ", "Via Roma 1", "name"),
        ("Sunny Loft", "", "address"),
        ("Sunny Loft", "   ", "address"),
    ],
)
def test_add_apartment_rejects_blank_fields(
    service: BookingService, name: str, address: str, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        service.add_apartment(name, address)


def test_update_apartment(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    updated = service.update_apartment(apartment.id, name="Sunny Studio")
    assert updated.name == "Sunny Studio"
    assert updated.address == "Via Roma 1"

    updated = service.update_apartment(apartment.id, address="Via Roma 2")
    assert updated.name == "Sunny Studio"
    assert updated.address == "Via Roma 2"


def test_update_requires_a_field(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    with pytest.raises(ValidationError):
        service.update_apartment(apartment.id)


def test_update_unknown_apartment(service: BookingService) -> None:
    with pytest.raises(NotFoundError):
        service.update_apartment(999, name="Nowhere")


def test_remove_apartment_hides_it_from_list(service: BookingService) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.remove_apartment(apartment.id)
    assert service.list_apartments() == []


def test_remove_unknown_apartment(service: BookingService) -> None:
    with pytest.raises(NotFoundError):
        service.remove_apartment(999)


def test_remove_apartment_with_active_booking_is_rejected(
    service: BookingService,
) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    service.create_booking(apartment.id, date(2026, 7, 1), date(2026, 7, 10))

    with pytest.raises(ConflictError, match="active bookings"):
        service.remove_apartment(apartment.id)
    assert service.list_apartments()[0].id == apartment.id


def test_remove_apartment_after_cancelling_keeps_history(
    service: BookingService,
) -> None:
    apartment = service.add_apartment("Sunny Loft", "Via Roma 1")
    booking = service.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    service.cancel_booking(booking.id)

    service.remove_apartment(apartment.id)
    assert service.list_apartments() == []

    bookings = service.list_bookings()
    assert len(bookings) == 1
    assert bookings[0].apartment_name == "Sunny Loft"
    assert bookings[0].status.value == "cancelled"
