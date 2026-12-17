"""Resource-oriented JSON endpoints for apartments and availability search."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from services.apartments.service import ApartmentsService
from .dependencies import get_apartments_service
from common.domain import parse_iso_date
from common.errors import ValidationError
from common.schemas import (
    ApartmentCreate,
    ApartmentOut,
    ApartmentUpdate,
    ErrorResponse,
)

router = APIRouter(prefix="/api")
apartments_router = APIRouter(prefix="/apartments", tags=["apartments"])
router.include_router(apartments_router)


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

ServiceDep = Annotated[ApartmentsService, Depends(get_apartments_service)]


def _apartment_out(apartment) -> ApartmentOut:
    return ApartmentOut(
        id=apartment.id,
        name=apartment.name,
        address=apartment.address,
    )


@apartments_router.get(
    "",
    response_model=list[ApartmentOut],
    summary="List or search apartments",
    description=(
        "List active apartments. Supplying both `available_from` and "
        "`available_to` returns only apartments with no active booking "
        "overlapping the half-open date range `[available_from, available_to)`."
    ),
    responses={400: VALIDATION_RESPONSE},
)
def list_apartments(
    service: ServiceDep,
    available_from: Annotated[
        str | None,
        Query(
            description="Start of the availability search (YYYY-MM-DD).",
            examples=["2026-07-05"],
        ),
    ] = None,
    available_to: Annotated[
        str | None,
        Query(
            description="End of the availability search (YYYY-MM-DD).",
            examples=["2026-07-08"],
        ),
    ] = None,
) -> list[ApartmentOut]:
    if (available_from is None) != (available_to is None):
        raise ValidationError(
            "Provide both available_from and available_to to filter by "
            "availability."
        )
    if available_from is not None and available_to is not None:
        start = parse_iso_date(available_from, "available_from")
        end = parse_iso_date(available_to, "available_to")
        apartments = service.search_apartments(start, end)
    else:
        apartments = service.list_apartments()
    return [_apartment_out(apartment) for apartment in apartments]


@apartments_router.post(
    "",
    response_model=ApartmentOut,
    status_code=201,
    summary="Add an apartment",
    responses={400: VALIDATION_RESPONSE},
)
def create_apartment(
    payload: ApartmentCreate,
    response: Response,
    service: ServiceDep,
) -> ApartmentOut:
    apartment = service.add_apartment(payload.name, payload.address)
    response.headers["Location"] = f"/api/apartments/{apartment.id}"
    return _apartment_out(apartment)


@apartments_router.get(
    "/{apartment_id}",
    response_model=ApartmentOut,
    summary="View an apartment",
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
    },
)
def get_apartment(
    apartment_id: int,
    service: ServiceDep,
) -> ApartmentOut:
    return _apartment_out(service.get_apartment(apartment_id))


@apartments_router.patch(
    "/{apartment_id}",
    response_model=ApartmentOut,
    summary="Update an apartment",
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
    },
)
def update_apartment(
    apartment_id: int,
    payload: ApartmentUpdate,
    service: ServiceDep,
) -> ApartmentOut:
    apartment = service.update_apartment(
        apartment_id,
        name=payload.name,
        address=payload.address,
    )
    return _apartment_out(apartment)


@apartments_router.delete(
    "/{apartment_id}",
    status_code=204,
    summary="Remove an apartment",
    description=(
        "Soft-delete an apartment so its booking history stays readable. "
        "Active bookings must be cancelled first."
    ),
    responses={
        400: VALIDATION_RESPONSE,
        404: NOT_FOUND_RESPONSE,
        409: CONFLICT_RESPONSE,
    },
)
def remove_apartment(
    apartment_id: int,
    service: ServiceDep,
) -> Response:
    service.remove_apartment(apartment_id)
    return Response(status_code=204)
