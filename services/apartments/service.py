"""Application service for apartments and availability search."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from services.apartments.store import ApartmentsStore
from common.domain import Apartment, DateRange, validate_text
from common.errors import ConflictError, NotFoundError, ValidationError


class ApartmentsService:
    """Validates apartment operations and publishes changes through the outbox."""

    def __init__(
        self,
        store: ApartmentsStore,
        *,
        on_change: Callable[[], object] | None = None,
    ) -> None:
        self.store = store
        self._on_change = on_change

    def _changed(self) -> None:
        if self._on_change is not None:
            self._on_change()

    def list_apartments(self) -> list[Apartment]:
        return self.store.list_apartments()

    def get_apartment(self, apartment_id: int) -> Apartment:
        apartment = self.store.get_apartment(apartment_id)
        if apartment is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")
        return apartment

    def add_apartment(self, name: str, address: str) -> Apartment:
        apartment = self.store.add_apartment(
            validate_text(name, "apartment name"),
            validate_text(address, "address"),
        )
        self._changed()
        return apartment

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
            name=validate_text(name, "apartment name")
            if name is not None
            else None,
            address=validate_text(address, "address")
            if address is not None
            else None,
        )
        if updated is None:
            raise NotFoundError(f"Apartment {apartment_id} not found.")
        self._changed()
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
        self._changed()

    def search_apartments(self, start: date, end: date) -> list[Apartment]:
        return self.store.list_available_apartments(DateRange(start, end))
