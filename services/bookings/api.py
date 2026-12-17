"""Resource-oriented JSON endpoints for bookings."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from services.bookings.service import BookingsService
from .dependencies import get_bookings_service
from common.domain import parse_iso_date
from common.errors import ValidationError
from common.schemas import (
    BookingCreate,
    BookingOut,
    BookingUpdate,
    ErrorResponse,
)

router = APIRouter(prefix="/api")
bookings_router = APIRouter(prefix="/bookings", tags=["bookings"])
router.include_router(bookings_router)


def _error_response(description: str, example: dict[str, object]) -> dict:
    return {
        "model": ErrorResponse,
        "description": description,
        "content": {
            "application/json": {"example": example},
        },
    }


VALIDATION_RESPONSE = _error_response(
    "The request contains invalid or incomplete input.",
    {
        "error": {
            "code": "validation_error",
            "message": "The apartment name must not be empty.",
        }
    },
)
NOT_FOUND_RESPONSE = _error_response(
    "The requested resource does not exist.",
    {
        "error": {
            "code": "not_found",
            "message": "Apartment 99 not found.",
        }
    },
)
CONFLICT_RESPONSE = _error_response(
    "The operation conflicts with the current state.",
    {
        "error": {
            "code": "conflict",
            "message": (
                "Apartment 1 is already booked from 2026-07-01 to "
                "2026-07-10 (booking 1)."
            ),
        }
    },
)

ServiceDep = Annotated[BookingsService, Depends(get_bookings_service)]


def _booking_out(booking) -> BookingOut:
    return BookingOut(
        id=booking.id,
        apartment_id=booking.apartment_id,
        apartment_name=booking.apartment_name,
        start_date=booking.start_date,
        end_date=booking.end_date,
        status=booking.status.value,
    )


@bookings_router.get(
    "",
    response_model=list[BookingOut],
    summary="List bookings",
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
    },
)
def list_bookings(
    service: ServiceDep,
    apartment_id: Annotated[
        int | None,
        Query(description="Only return bookings for this apartment."),
    ] = None,
    status: Annotated[
        str,
        Query(
            description="Filter by status: active, cancelled, or all.",
            examples=["all"],
        ),
    ] = "all",
) -> list[BookingOut]:
    bookings = service.list_bookings(
        apartment_id=apartment_id,
        status=status,
    )
    return [_booking_out(booking) for booking in bookings]


@bookings_router.post(
    "",
    response_model=BookingOut,
    status_code=201,
    summary="Create a booking",
    description=(
        "Create an active booking. Overlaps with another active booking for "
        "the same apartment are rejected with 409."
    ),
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
        409: CONFLICT_RESPONSE,
    },
)
def create_booking(
    payload: BookingCreate,
    response: Response,
    service: ServiceDep,
) -> BookingOut:
    start = parse_iso_date(payload.start_date, "start_date")
    end = parse_iso_date(payload.end_date, "end_date")
    booking = service.create_booking(payload.apartment_id, start, end)
    response.headers["Location"] = f"/api/bookings/{booking.id}"
    return _booking_out(booking)


@bookings_router.get(
    "/{booking_id}",
    response_model=BookingOut,
    summary="View a booking",
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
    },
)
def get_booking(
    booking_id: int,
    service: ServiceDep,
) -> BookingOut:
    return _booking_out(service.get_booking(booking_id))


@bookings_router.patch(
    "/{booking_id}",
    response_model=BookingOut,
    summary="Change booking dates",
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
        409: CONFLICT_RESPONSE,
    },
)
def change_booking(
    booking_id: int,
    payload: BookingUpdate,
    service: ServiceDep,
) -> BookingOut:
    start = (
        parse_iso_date(payload.start_date, "start_date")
        if payload.start_date is not None
        else None
    )
    end = (
        parse_iso_date(payload.end_date, "end_date")
        if payload.end_date is not None
        else None
    )
    booking = service.change_booking(booking_id, start=start, end=end)
    return _booking_out(booking)


@bookings_router.post(
    "/{booking_id}/cancel",
    response_model=BookingOut,
    summary="Cancel a booking",
    description=(
        "Cancel an active booking and keep it for history. Cancelling an "
        "already cancelled booking returns 409."
    ),
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
        409: CONFLICT_RESPONSE,
    },
)
def cancel_booking(
    booking_id: int,
    service: ServiceDep,
) -> BookingOut:
    return _booking_out(service.cancel_booking(booking_id))
