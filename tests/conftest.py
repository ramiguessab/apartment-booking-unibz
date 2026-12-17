from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.apartments.app import create_app as create_apartments_app
from services.bookings.app import create_app as create_bookings_app
from common.events import LocalEventPublisher
from cli.service import BookingService


class GatewayDispatcher:
    """Test-only ASGI router mirroring the nginx gateway path rules."""

    def __init__(self, apartments_app: FastAPI, bookings_app: FastAPI) -> None:
        self.apartments_app = apartments_app
        self.bookings_app = bookings_app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    for app in (self.apartments_app, self.bookings_app):
                        runtime = getattr(app.state, "runtime", None)
                        if runtime is not None:
                            runtime.stop()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        path = scope.get("path", "")
        if path == "/api/bookings" or path.startswith("/api/bookings/"):
            app = self.bookings_app
        else:
            app = self.apartments_app
        await app(scope, receive, send)


def build_gateway(
    database: Path,
    bus: LocalEventPublisher | None = None,
) -> GatewayDispatcher:
    shared_bus = bus or LocalEventPublisher()
    apartments_app = create_apartments_app(database, bus=shared_bus)
    bookings_app = create_bookings_app(database, bus=shared_bus)
    return GatewayDispatcher(apartments_app, bookings_app)


@pytest.fixture
def service(tmp_path: Path) -> Iterator[BookingService]:
    with BookingService(tmp_path / "test.db") as booking_service:
        yield booking_service


@pytest.fixture
def cli_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "cli.db"
    monkeypatch.setenv("APARTMENT_BOOKING_DB", str(path))
    return path


@pytest.fixture
def gateway_factory():
    def factory(database: Path) -> GatewayDispatcher:
        return build_gateway(database)

    return factory


@pytest.fixture
def web_app(tmp_path: Path) -> GatewayDispatcher:
    return build_gateway(tmp_path / "web.db")


@pytest.fixture
def client(web_app: GatewayDispatcher) -> Iterator[TestClient]:
    with TestClient(web_app) as test_client:
        yield test_client


@pytest.fixture
def web_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "env-web.db"
    monkeypatch.setenv("APARTMENT_BOOKING_DB", str(path))
    return path
