from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from services.apartments.app import (
    create_app as create_apartments_app,
)
from services.bookings.app import (
    create_app as create_bookings_app,
)
from common.openapi import merge_openapi

SPEC_PATH = Path(__file__).resolve().parents[1] / "documentation" / "openapi.json"


def merged_openapi() -> dict:
    return merge_openapi(
        create_apartments_app().openapi(),
        create_bookings_app().openapi(),
    )


def test_committed_openapi_spec_matches_app() -> None:
    committed = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    generated = json.loads(json.dumps(merged_openapi()))
    assert committed == generated


def test_openapi_documents_all_endpoints_and_errors() -> None:
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    paths = spec["paths"]

    assert set(paths) == {
        "/api",
        "/api/apartments",
        "/api/apartments/{apartment_id}",
        "/api/bookings",
        "/api/bookings/{booking_id}",
        "/api/bookings/{booking_id}/cancel",
        "/health",
    }
    assert set(paths["/api"]) == {"get"}
    assert "examples" in spec["components"]["schemas"]["ApiIndexResponse"]
    assert set(paths["/api/apartments"]) == {"get", "post"}
    assert set(paths["/api/apartments/{apartment_id}"]) == {
        "get",
        "patch",
        "delete",
    }
    assert set(paths["/api/bookings"]) == {"get", "post"}
    assert set(paths["/api/bookings/{booking_id}"]) == {"get", "patch"}
    assert set(paths["/api/bookings/{booking_id}/cancel"]) == {"post"}

    list_params = {
        parameter["name"]
        for parameter in paths["/api/apartments"]["get"]["parameters"]
    }
    assert list_params == {"available_from", "available_to"}
    booking_list_params = {
        parameter["name"]
        for parameter in paths["/api/bookings"]["get"]["parameters"]
    }
    assert booking_list_params == {"apartment_id", "status"}

    for path, path_item in paths.items():
        for operation in path_item.values():
            responses = operation["responses"]
            assert "422" not in responses
            if path not in {"/health", "/api"}:
                assert "400" in responses

    assert "404" in paths["/api/apartments/{apartment_id}"]["get"]["responses"]
    assert "409" in paths["/api/apartments/{apartment_id}"]["delete"]["responses"]
    assert "409" in paths["/api/bookings"]["post"]["responses"]
    assert "409" in paths["/api/bookings/{booking_id}/cancel"]["post"]["responses"]

    error_response = paths["/api/bookings"]["post"]["responses"]["409"]
    assert error_response["description"]
    assert "example" in error_response["content"]["application/json"]
    assert "error" in error_response["content"]["application/json"]["example"]

    schemas = spec["components"]["schemas"]
    assert "examples" in schemas["ApartmentCreate"]
    assert "examples" in schemas["BookingOut"]
    assert "examples" in schemas["ErrorResponse"]


def test_openapi_and_docs_are_served(client: TestClient) -> None:
    live = client.get("/openapi.json")
    assert live.status_code == 200
    assert "/api/apartments" in live.json()["paths"]
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
