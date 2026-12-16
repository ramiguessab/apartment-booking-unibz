from __future__ import annotations

from fastapi.testclient import TestClient


def add_apartment(
    client: TestClient,
    name: str = "Sunny Loft",
    address: str = "Via Roma 1, Bolzano",
) -> dict:
    response = client.post(
        "/api/apartments",
        json={"name": name, "address": address},
    )
    assert response.status_code == 201
    return response.json()


def create_booking(
    client: TestClient,
    apartment_id: int,
    start_date: str = "2026-07-01",
    end_date: str = "2026-07-10",
) -> dict:
    response = client.post(
        "/api/bookings",
        json={
            "apartment_id": apartment_id,
            "start_date": start_date,
            "end_date": end_date,
        },
    )
    assert response.status_code == 201
    return response.json()


def error_code(response) -> str:
    return response.json()["error"]["code"]


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_api_index_endpoint(client: TestClient) -> None:
    expected = {
        "name": "Apartment Booking API",
        "version": "1.0.0",
        "documentation": "/docs",
        "openapi": "/openapi.json",
        "resources": {
            "apartments": "/api/apartments",
            "bookings": "/api/bookings",
        },
    }
    for path in ["/api", "/api/"]:
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200
        assert response.json() == expected


def test_collection_routes_do_not_redirect(client: TestClient) -> None:
    for path in ["/api", "/api/", "/api/apartments", "/api/bookings"]:
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200


def test_apartment_resource_lifecycle(client: TestClient) -> None:
    assert client.get("/api/apartments").json() == []

    created = client.post(
        "/api/apartments",
        json={"name": " Sunny Loft ", "address": " Via Roma 1, Bolzano "},
    )
    assert created.status_code == 201
    assert created.headers["location"] == "/api/apartments/1"
    assert created.json() == {
        "id": 1,
        "name": "Sunny Loft",
        "address": "Via Roma 1, Bolzano",
    }

    fetched = client.get("/api/apartments/1")
    assert fetched.status_code == 200
    assert fetched.json() == created.json()

    updated = client.patch("/api/apartments/1", json={"name": "Sunny Studio"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Sunny Studio"
    assert updated.json()["address"] == "Via Roma 1, Bolzano"

    deleted = client.delete("/api/apartments/1")
    assert deleted.status_code == 204
    assert deleted.content == b""

    missing = client.get("/api/apartments/1")
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {
            "code": "not_found",
            "message": "Apartment 1 not found.",
        }
    }


def test_apartment_validation_errors(client: TestClient) -> None:
    blank = client.post(
        "/api/apartments",
        json={"name": "   ", "address": "Via Roma 1"},
    )
    assert blank.status_code == 400
    assert error_code(blank) == "validation_error"
    assert "must not be empty" in blank.json()["error"]["message"]

    missing_field = client.post("/api/apartments", json={"name": "Loft"})
    assert missing_field.status_code == 400
    assert error_code(missing_field) == "validation_error"
    assert "address" in missing_field.json()["error"]["message"]

    extra_field = client.post(
        "/api/apartments",
        json={"name": "Loft", "address": "Via Roma 1", "unknown": True},
    )
    assert extra_field.status_code == 400
    assert error_code(extra_field) == "validation_error"

    empty_patch = client.post(
        "/api/apartments",
        json={"name": "Loft", "address": "Via Roma 1"},
    )
    apartment_id = empty_patch.json()["id"]
    response = client.patch(f"/api/apartments/{apartment_id}", json={})
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_apartment_not_found_errors(client: TestClient) -> None:
    for method, kwargs in [
        ("get", {}),
        ("patch", {"json": {"name": "Nowhere"}}),
        ("delete", {}),
    ]:
        response = getattr(client, method)("/api/apartments/999", **kwargs)
        assert response.status_code == 404
        assert error_code(response) == "not_found"


def test_invalid_path_parameter_returns_error_envelope(client: TestClient) -> None:
    response = client.get("/api/apartments/not-an-id")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_remove_apartment_with_active_booking_conflicts(
    client: TestClient,
) -> None:
    apartment = add_apartment(client)
    booking = create_booking(client, apartment["id"])

    response = client.delete(f"/api/apartments/{apartment['id']}")
    assert response.status_code == 409
    assert error_code(response) == "conflict"
    assert "active bookings" in response.json()["error"]["message"]

    cancelled = client.post(f"/api/bookings/{booking['id']}/cancel")
    assert cancelled.status_code == 200
    assert client.delete(f"/api/apartments/{apartment['id']}").status_code == 204
    assert client.get(f"/api/bookings/{booking['id']}").status_code == 200


def test_availability_search_query(client: TestClient) -> None:
    sunny = add_apartment(client, "Sunny Loft")
    mountain = add_apartment(client, "Mountain View", "Via Dolomiti 7")
    create_booking(client, sunny["id"], "2026-07-01", "2026-07-10")

    response = client.get(
        "/api/apartments",
        params={
            "available_from": "2026-07-05",
            "available_to": "2026-07-08",
        },
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [mountain["id"]]

    adjacent = client.get(
        "/api/apartments",
        params={
            "available_from": "2026-07-10",
            "available_to": "2026-07-12",
        },
    )
    assert adjacent.status_code == 200
    assert {item["id"] for item in adjacent.json()} == {
        sunny["id"],
        mountain["id"],
    }

    partial = client.get(
        "/api/apartments",
        params={"available_from": "2026-07-01"},
    )
    assert partial.status_code == 400
    assert error_code(partial) == "validation_error"

    bad_date = client.get(
        "/api/apartments",
        params={
            "available_from": "2026-7-1",
            "available_to": "2026-07-10",
        },
    )
    assert bad_date.status_code == 400
    assert "YYYY-MM-DD" in bad_date.json()["error"]["message"]


def test_booking_resource_lifecycle(client: TestClient) -> None:
    apartment = add_apartment(client)
    created = client.post(
        "/api/bookings",
        json={
            "apartment_id": apartment["id"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-10",
        },
    )
    assert created.status_code == 201
    assert created.headers["location"] == "/api/bookings/1"
    booking = created.json()
    assert booking == {
        "id": 1,
        "apartment_id": apartment["id"],
        "apartment_name": "Sunny Loft",
        "start_date": "2026-07-01",
        "end_date": "2026-07-10",
        "status": "active",
    }

    fetched = client.get("/api/bookings/1")
    assert fetched.status_code == 200
    assert fetched.json() == booking

    changed = client.patch("/api/bookings/1", json={"end_date": "2026-07-12"})
    assert changed.status_code == 200
    assert changed.json()["end_date"] == "2026-07-12"

    cancelled = client.post("/api/bookings/1/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    assert client.post("/api/bookings/1/cancel").status_code == 409
    assert client.patch("/api/bookings/1", json={"end_date": "2026-07-14"}).status_code == 409


def test_booking_list_filters(client: TestClient) -> None:
    sunny = add_apartment(client, "Sunny Loft")
    mountain = add_apartment(client, "Mountain View", "Via Dolomiti 7")
    active = create_booking(client, sunny["id"])
    cancelled = create_booking(
        client,
        mountain["id"],
        "2026-08-01",
        "2026-08-10",
    )
    client.post(f"/api/bookings/{cancelled['id']}/cancel")

    assert len(client.get("/api/bookings").json()) == 2
    assert [b["id"] for b in client.get("/api/bookings", params={"status": "active"}).json()] == [active["id"]]
    assert [b["id"] for b in client.get("/api/bookings", params={"status": "cancelled"}).json()] == [cancelled["id"]]
    assert [b["id"] for b in client.get("/api/bookings", params={"apartment_id": sunny["id"]}).json()] == [active["id"]]

    bad_status = client.get("/api/bookings", params={"status": "maybe"})
    assert bad_status.status_code == 400
    assert error_code(bad_status) == "validation_error"

    unknown_apartment = client.get("/api/bookings", params={"apartment_id": 999})
    assert unknown_apartment.status_code == 404
    assert error_code(unknown_apartment) == "not_found"


def test_booking_conflicts_and_validation(client: TestClient) -> None:
    apartment = add_apartment(client)
    create_booking(client, apartment["id"], "2026-07-01", "2026-07-10")

    overlap = client.post(
        "/api/bookings",
        json={
            "apartment_id": apartment["id"],
            "start_date": "2026-07-09",
            "end_date": "2026-07-12",
        },
    )
    assert overlap.status_code == 409
    assert error_code(overlap) == "conflict"
    assert "already booked" in overlap.json()["error"]["message"]

    invalid_range = client.post(
        "/api/bookings",
        json={
            "apartment_id": apartment["id"],
            "start_date": "2026-07-12",
            "end_date": "2026-07-12",
        },
    )
    assert invalid_range.status_code == 400
    assert error_code(invalid_range) == "validation_error"

    invalid_date = client.post(
        "/api/bookings",
        json={
            "apartment_id": apartment["id"],
            "start_date": "2026-07-32",
            "end_date": "2026-08-01",
        },
    )
    assert invalid_date.status_code == 400
    assert "YYYY-MM-DD" in invalid_date.json()["error"]["message"]

    unknown_apartment = client.post(
        "/api/bookings",
        json={
            "apartment_id": 999,
            "start_date": "2026-07-01",
            "end_date": "2026-07-10",
        },
    )
    assert unknown_apartment.status_code == 404

    empty_patch = client.patch("/api/bookings/1", json={})
    assert empty_patch.status_code == 400
    assert error_code(empty_patch) == "validation_error"

    unknown_booking = client.get("/api/bookings/999")
    assert unknown_booking.status_code == 404
    assert client.post("/api/bookings/999/cancel").status_code == 404
