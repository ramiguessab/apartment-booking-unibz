"""Application service for bookings."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from services.bookings.store import BookingsStore
from common.domain import Booking, BookingStatus, DateRange
from common.errors import ConflictError, NotFoundError, ValidationError

VALID_STATUS_FILTERS = {
    BookingStatus.ACTIVE.value,
    BookingStatus.CANCELLED.value,
    "all",
}


class BookingsService:
    """Validates booking rules against the local apartment projection."""

    def __init__(
        self,
        store: BookingsStore,
        *,
        on_change: Callable[[], object] | None = None,
    ) -> None:
        self.store = store
        self._on_change = on_change

    def _changed(self) -> None:
        if self._on_change is not None:
            self._on_change()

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

        status_filter = None if status == "all" else BookingStatus(status)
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
        booking = self.store.add_booking(apartment_id, date_range)
        self._changed()
        return booking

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
        self._changed()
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
        self._changed()
        return cancelled
