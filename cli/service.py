"""Local composite service used by the retained CLI and unit tests.

The deployed application runs the apartments and bookings services in two
containers connected through RabbitMQ. The CLI keeps the convenience of one
process by wiring both services together with an in-process synchronous
event bus.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from services.apartments.service import ApartmentsService
from services.apartments.store import ApartmentsStore
from services.bookings.service import BookingsService
from services.bookings.store import BookingsStore
from common.domain import Apartment, Booking
from common.events import BOOKING_EVENT_TYPES, APARTMENT_EVENT_TYPES, LocalEventPublisher
from common.runtime import EventRuntime


class BookingService:
    """Facade over both bounded contexts for local CLI usage and unit tests."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = db_path
        self.bus = LocalEventPublisher()
        self.apartments_store = ApartmentsStore(db_path)
        self.bookings_store = BookingsStore(db_path)

        self.apartments_runtime = EventRuntime(
            db_path,
            store_factory=ApartmentsStore,
            apply_method="apply_booking_event",
            sync_method="sync_bookings_projection_from_source",
            queue_name="local.apartments.bookings",
            routing_keys=tuple(sorted(BOOKING_EVENT_TYPES)),
            bus=self.bus,
        )
        self.bookings_runtime = EventRuntime(
            db_path,
            store_factory=BookingsStore,
            apply_method="apply_apartment_event",
            sync_method="sync_apartments_projection_from_source",
            queue_name="local.bookings.apartments",
            routing_keys=tuple(sorted(APARTMENT_EVENT_TYPES)),
            bus=self.bus,
        )
        self.apartments_runtime.start()
        self.bookings_runtime.start()

        self.apartments = ApartmentsService(
            self.apartments_store, on_change=self.apartments_runtime.on_change
        )
        self.bookings = BookingsService(
            self.bookings_store, on_change=self.bookings_runtime.on_change
        )

    def close(self) -> None:
        self.apartments_runtime.stop()
        self.bookings_runtime.stop()
        self.apartments_store.close()
        self.bookings_store.close()

    def __enter__(self) -> BookingService:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Apartments
    # ------------------------------------------------------------------
    def list_apartments(self) -> list[Apartment]:
        return self.apartments.list_apartments()

    def get_apartment(self, apartment_id: int) -> Apartment:
        return self.apartments.get_apartment(apartment_id)

    def add_apartment(self, name: str, address: str) -> Apartment:
        return self.apartments.add_apartment(name, address)

    def update_apartment(
        self,
        apartment_id: int,
        *,
        name: str | None = None,
        address: str | None = None,
    ) -> Apartment:
        return self.apartments.update_apartment(
            apartment_id, name=name, address=address
        )

    def remove_apartment(self, apartment_id: int) -> None:
        self.apartments.remove_apartment(apartment_id)

    def search_apartments(self, start: date, end: date) -> list[Apartment]:
        return self.apartments.search_apartments(start, end)

    # ------------------------------------------------------------------
    # Bookings
    # ------------------------------------------------------------------
    def get_booking(self, booking_id: int) -> Booking:
        return self.bookings.get_booking(booking_id)

    def list_bookings(
        self,
        *,
        apartment_id: int | None = None,
        status: str = "all",
    ) -> list[Booking]:
        return self.bookings.list_bookings(
            apartment_id=apartment_id, status=status
        )

    def create_booking(
        self, apartment_id: int, start: date, end: date
    ) -> Booking:
        return self.bookings.create_booking(apartment_id, start, end)

    def change_booking(
        self,
        booking_id: int,
        *,
        start: date | None = None,
        end: date | None = None,
    ) -> Booking:
        return self.bookings.change_booking(
            booking_id, start=start, end=end
        )

    def cancel_booking(self, booking_id: int) -> Booking:
        return self.bookings.cancel_booking(booking_id)
