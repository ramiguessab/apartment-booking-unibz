"""Domain model for the apartment booking application.

The model is deliberately free of CLI and database concerns. Dates are stored
as :class:`datetime.date` values; the persistence layer converts them to ISO
strings. Booking date ranges are half-open: ``[start, end)``. A guest checking
out on 10 July therefore frees the apartment for a check-in on 10 July.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from .errors import ValidationError

_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BookingStatus(StrEnum):
    """Lifecycle state of a booking."""

    ACTIVE = "active"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Apartment:
    """A bookable apartment."""

    id: int
    name: str
    address: str
    active: bool = True


@dataclass(frozen=True, slots=True)
class DateRange:
    """A half-open date range ``[start, end)``."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.start >= self.end:
            raise ValidationError(
                "The start date must be before the end date "
                f"(got {self.start.isoformat()} to {self.end.isoformat()})."
            )

    def overlaps(self, other: DateRange) -> bool:
        """Return whether two half-open ranges share at least one night."""
        return self.start <= other.end and other.start <= self.end

    def __str__(self) -> str:
        return f"{self.start.isoformat()} to {self.end.isoformat()}"


@dataclass(frozen=True, slots=True)
class Booking:
    """A stay in an apartment."""

    id: int
    apartment_id: int
    apartment_name: str
    start_date: date
    end_date: date
    status: BookingStatus

    @property
    def date_range(self) -> DateRange:
        return DateRange(self.start_date, self.end_date)


def parse_iso_date(value: str, field: str = "date") -> date:
    """Parse a strict ``YYYY-MM-DD`` date with a helpful error message."""
    candidate = value.strip()
    if not _DATE_PATTERN.fullmatch(candidate):
        raise ValidationError(
            f"Invalid {field} '{value}': expected a date in YYYY-MM-DD format."
        )
    try:
        return date.fromisoformat(candidate)
    except ValueError as exc:
        raise ValidationError(
            f"Invalid {field} '{value}': expected a real date in YYYY-MM-DD format."
        ) from exc


def validate_text(value: str, field: str) -> str:
    """Trim and validate a required free-text field."""
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"The {field} must not be empty.")
    return cleaned
