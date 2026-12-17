#!/usr/bin/env python3
"""End-to-end smoke test through the public gateway URL.

Uses only the standard library so CI can run it without installing project
dependencies. Exercises gateway routing, both backend services, the shared
SQLite volume, and message-queue projections with bounded retries for eventual
consistency.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

BASE_URL = os.environ.get(
    "APARTMENT_BOOKING_BASE_URL", "http://localhost:8000"
).rstrip("/")


def request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any, str]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        f"{BASE_URL}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            body = response.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else None
            except json.JSONDecodeError:
                parsed = None
            return response.status, parsed, body
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = None
        return error.code, parsed, body


def wait_for(
    description: str,
    expectation,
    *,
    attempts: int = 40,
    delay: float = 0.25,
):
    last = None
    for _ in range(attempts):
        last = expectation()
        if last[0]:
            return last[1]
        time.sleep(delay)
    raise AssertionError(
        f"Timed out waiting for {description}; last result: {last}"
    )


def main() -> None:
    status, payload, _ = request("GET", "/health")
    assert status == 200 and payload == {"status": "ok"}, (status, payload)

    status, _, page = request("GET", "/")
    assert status == 200 and "Apartment" in page, "frontend not served"

    status, spec, _ = request("GET", "/openapi.json")
    assert status == 200
    for path in [
        "/api/apartments",
        "/api/bookings",
        "/api/bookings/{booking_id}/cancel",
    ]:
        assert path in spec["paths"], f"merged OpenAPI missing {path}"

    status, apartment, _ = request(
        "POST",
        "/api/apartments",
        {"name": "Sunny Loft", "address": "Via Roma 1, Bolzano"},
    )
    assert status == 201, (status, apartment)
    apartment_id = apartment["id"]

    # The booking service learns apartments through the queue, so allow a
    # short propagation window on a fresh stack.
    def create_booking():
        status, booking, _ = request(
            "POST",
            "/api/bookings",
            {
                "apartment_id": apartment_id,
                "start_date": "2026-07-01",
                "end_date": "2026-07-10",
            },
        )
        return status == 201, booking

    booking = wait_for("booking service apartment projection", create_booking)
    booking_id = booking["id"]
    assert booking["apartment_name"] == "Sunny Loft", booking

    status, conflict, _ = request(
        "POST",
        "/api/bookings",
        {
            "apartment_id": apartment_id,
            "start_date": "2026-07-09",
            "end_date": "2026-07-12",
        },
    )
    assert status == 409 and conflict["error"]["code"] == "conflict", (
        status,
        conflict,
    )

    search_path = (
        "/api/apartments?"
        + urllib.parse.urlencode(
            {"available_from": "2026-07-05", "available_to": "2026-07-08"}
        )
    )

    def apartment_hidden_by_booking():
        status, apartments, _ = request("GET", search_path)
        return (
            status == 200
            and apartment_id not in [item["id"] for item in apartments],
            (status, apartments),
        )

    wait_for(
        "booking event in apartments availability projection",
        apartment_hidden_by_booking,
    )

    status, renamed, _ = request(
        "PATCH",
        f"/api/apartments/{apartment_id}",
        {"name": "Sunny Studio"},
    )
    assert status == 200 and renamed["name"] == "Sunny Studio", (
        status,
        renamed,
    )

    def booking_name_updated():
        status, current, _ = request("GET", f"/api/bookings/{booking_id}")
        return (
            status == 200 and current["apartment_name"] == "Sunny Studio",
            (status, current),
        )

    wait_for("apartment rename event in bookings projection", booking_name_updated)

    status, cancelled, _ = request(
        "POST", f"/api/bookings/{booking_id}/cancel"
    )
    assert status == 200 and cancelled["status"] == "cancelled", (
        status,
        cancelled,
    )

    def apartment_available_again():
        status, apartments, _ = request("GET", search_path)
        return (
            status == 200
            and apartment_id in [item["id"] for item in apartments],
            (status, apartments),
        )

    wait_for(
        "booking cancellation event in apartments projection",
        apartment_available_again,
    )

    def remove_apartment():
        status, payload, _ = request("DELETE", f"/api/apartments/{apartment_id}")
        return status == 204, (status, payload)

    wait_for("cancelled booking event before removing apartment", remove_apartment)

    status, history, _ = request("GET", f"/api/bookings/{booking_id}")
    assert status == 200 and history["status"] == "cancelled", (
        status,
        history,
    )
    print("Smoke test passed through gateway at", BASE_URL)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Smoke test failed: {error}", file=sys.stderr)
        raise
