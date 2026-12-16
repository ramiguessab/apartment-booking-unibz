"""Application service: the use cases behind the command-line API."""

from __future__ import annotations

from datetime import date

from .domain import (
    Apartment,
    Booking,
    BookingStatus,
    DateRange,
    validate_text,
)
from .errors import ConflictError, NotFoundError, ValidationError
from .store import Store

VALID_STATUS_FILTERS = {
    BookingStatus.ACTIVE.value,
    BookingStatus.CANCELLED.value,
    "all",
}


class BookingService:
    """Coordinates validation, business rules, and persistence."""

    def __init__(self, store: Store) -> None:
        self.store = store

    # ------------------------------------------------------------------
    # Apartments
    # ------------------------------------------------------------------
    def list_apartments(self) -> list[Apartment]:
        return self.store.list_apartments()

    def get_apartment(self, apartment_id: int) -> Apartment:
        apartment = self.store.get_apartment(apartment_id)
        if apartment is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")
        return apartment

    def add_apartment(self, name: str, address: str) -> Apartment:
        return self.store.add_apartment(
            validate_text(name, "apartment name"),
            validate_text(address, "address"),
        )

    def update_apartment(
        self,
        apartment_id: int,
        *,
        name: str | None = None,
        address: str | None = None,
    ) -> Apartment:
        if name is None and address is None:
            raise ValidationError(
                "Provide at least one of name or address to update."
            )

        if self.store.get_apartment(apartment_id) is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")

        updated = self.store.update_apartment(
            apartment_id,
            name=validate_text(name, "apartment name") if name is not None else None,
            address=validate_text(address, "address") if address is not None else None,
        )
        if updated is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")
        return updated

    def remove_apartment(self, apartment_id: int) -> None:
        if self.store.get_apartment(apartment_id) is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")
        if self.store.has_active_bookings(apartment_id):
            raise ConflictError(
                f"Apartment {apartment_id} has active bookings; "
                "cancel them before removing it."
            )
        if not self.store.remove_apartment(apartment_id):
            raise NotFoundError(f"Apartment {apartment_id} not found.")

    def search_apartments(self, start: date, end: date) -> list[Apartment]:
        return self.store.list_available_apartments(DateRange(start, end))

    # ------------------------------------------------------------------
    # Bookings
    # ------------------------------------------------------------------
    def get_booking(self, booking_id: int) -> Booking:
        booking = self.store.get_booking(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking {booking_id} not found.")
        return booking

    def list_bookings(
        self,
        *,
        apartment_id: int | None = None,
        status: str = "all",
    ) -> list[Booking]:
        if status not in VALID_STATUS_FILTERS:
            raise ValidationError(
                f"Invalid status '{status}'; use active, cancelled, or all."
            )
        if (
            apartment_id is not None
            and self.store.get_apartment(
                apartment_id, include_inactive=True
            )
            is None
        ):
            raise NotFoundError(f"Apartment {apartment_id} not found.")

        status_filter = (
            None if status == "all" else BookingStatus(status)
        )
        return self.store.list_bookings(
            apartment_id=apartment_id,
            status=status_filter,
        )

    def create_booking(
        self, apartment_id: int, start: date, end: date
    ) -> Booking:
        if self.store.get_apartment(apartment_id) is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")

        date_range = DateRange(start, end)
        overlapping = self.store.find_overlapping_booking(
            apartment_id, date_range
        )
        if overlapping is not None:
            raise ConflictError(
                f"Apartment {apartment_id} is already booked from "
                f"{overlapping.start_date.isoformat()} to "
                f"{overlapping.end_date.isoformat()} "
                f"(booking {overlapping.id})."
            )
        return self.store.add_booking(apartment_id, date_range)

    def change_booking(
        self,
        booking_id: int,
        *,
        start: date | None = None,
        end: date | None = None,
    ) -> Booking:
        booking = self.store.get_booking(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking {booking_id} not found.")
        if booking.status is not BookingStatus.ACTIVE:
            raise ConflictError(
                f"Booking {booking_id} is cancelled and cannot be changed."
            )
        if start is None and end is None:
            raise ValidationError(
                "Provide at least one of start_date or end_date to change a booking."
            )

        date_range = DateRange(
            start if start is not None else booking.start_date,
            end if end is not None else booking.end_date,
        )
        overlapping = self.store.find_overlapping_booking(
            booking.apartment_id,
            date_range,
            exclude_booking_id=booking_id,
        )
        if overlapping is not None:
            raise ConflictError(
                f"Apartment {booking.apartment_id} is already booked from "
                f"{overlapping.start_date.isoformat()} to "
                f"{overlapping.end_date.isoformat()} "
                f"(booking {overlapping.id})."
            )

        updated = self.store.update_booking_dates(booking_id, date_range)
        if updated is None:
            raise ConflictError(
                f"Booking {booking_id} is cancelled and cannot be changed."
            )
        return updated

    def cancel_booking(self, booking_id: int) -> Booking:
        booking = self.store.get_booking(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking {booking_id} not found.")
        if booking.status is not BookingStatus.ACTIVE:
            raise ConflictError(f"Booking {booking_id} is already cancelled.")

        cancelled = self.store.cancel_booking(booking_id)
        if cancelled is None:
            raise ConflictError(f"Booking {booking_id} is already cancelled.")
        return cancelled
