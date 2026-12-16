"""Pydantic request and response models for the JSON API."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class ApartmentOut(BaseModel):
    """An active apartment in the catalogue."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": 1,
                    "name": "Sunny Loft",
                    "address": "Via Roma 1, Bolzano",
                }
            ]
        }
    )

    id: int = Field(description="Unique apartment identifier.")
    name: str = Field(description="Apartment name.", examples=["Sunny Loft"])
    address: str = Field(
        description="Street address.",
        examples=["Via Roma 1, Bolzano"],
    )


class ApartmentCreate(BaseModel):
    """Fields needed to add an apartment."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "name": "Sunny Loft",
                    "address": "Via Roma 1, Bolzano",
                }
            ]
        },
    )

    name: str = Field(description="Apartment name.")
    address: str = Field(description="Street address.")


class ApartmentUpdate(BaseModel):
    """Fields to change on an apartment; at least one is required."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [{"name": "Sunny Studio"}]
        },
    )

    name: str | None = Field(
        default=None,
        description="New apartment name.",
    )
    address: str | None = Field(
        default=None,
        description="New street address.",
    )


class BookingCreate(BaseModel):
    """Fields needed to create a booking."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "apartment_id": 1,
                    "start_date": "2026-07-01",
                    "end_date": "2026-07-10",
                }
            ]
        },
    )

    apartment_id: int = Field(description="Apartment to book.")
    start_date: str = Field(
        description="Check-in date in strict YYYY-MM-DD format.",
        examples=["2026-07-01"],
    )
    end_date: str = Field(
        description="Check-out date in strict YYYY-MM-DD format.",
        examples=["2026-07-10"],
    )


class BookingUpdate(BaseModel):
    """Fields to change on an active booking; at least one is required."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [{"end_date": "2026-07-12"}]
        },
    )

    start_date: str | None = Field(
        default=None,
        description="New check-in date in strict YYYY-MM-DD format.",
        examples=["2026-07-02"],
    )
    end_date: str | None = Field(
        default=None,
        description="New check-out date in strict YYYY-MM-DD format.",
        examples=["2026-07-12"],
    )


class BookingOut(BaseModel):
    """A booking, including cancelled bookings kept for history."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": 1,
                    "apartment_id": 1,
                    "apartment_name": "Sunny Loft",
                    "start_date": "2026-07-01",
                    "end_date": "2026-07-10",
                    "status": "active",
                }
            ]
        }
    )

    id: int = Field(description="Unique booking identifier.")
    apartment_id: int = Field(description="Booked apartment identifier.")
    apartment_name: str = Field(description="Booked apartment name.")
    start_date: date = Field(description="Check-in date (inclusive).")
    end_date: date = Field(description="Check-out date (exclusive).")
    status: str = Field(
        description="Booking status: active or cancelled.",
        examples=["active"],
    )


class ErrorDetail(BaseModel):
    """Machine-friendly error code and human-readable message."""

    code: str = Field(
        description="Error category.",
        examples=["conflict"],
    )
    message: str = Field(
        description="Human-readable explanation.",
        examples=[
            "Apartment 1 is already booked from 2026-07-01 to 2026-07-10 "
            "(booking 1)."
        ],
    )


class ErrorResponse(BaseModel):
    """Standard error envelope used by the JSON API."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "error": {
                        "code": "not_found",
                        "message": "Apartment 99 not found.",
                    }
                }
            ]
        }
    )

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Simple liveness response."""

    status: str = Field(examples=["ok"])


class ApiIndexResponse(BaseModel):
    """Entry point describing the API and its main resources."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Apartment Booking API",
                    "version": "1.0.0",
                    "documentation": "/docs",
                    "openapi": "/openapi.json",
                    "resources": {
                        "apartments": "/api/apartments",
                        "bookings": "/api/bookings",
                    },
                }
            ]
        }
    )

    name: str = Field(description="API name.")
    version: str = Field(description="API version.")
    documentation: str = Field(description="Swagger UI path.")
    openapi: str = Field(description="OpenAPI JSON path.")
    resources: dict[str, str] = Field(
        description="Main resource collection paths."
    )
