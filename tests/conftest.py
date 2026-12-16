from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apartment_booking.service import BookingService
from apartment_booking.store import Store
from apartment_booking.web import create_app


@pytest.fixture
def store(tmp_path: Path) -> Store:
    database = Store(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def service(store: Store) -> BookingService:
    return BookingService(store)


@pytest.fixture
def cli_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "cli.db"
    monkeypatch.setenv("APARTMENT_BOOKING_DB", str(path))
    return path


@pytest.fixture
def web_app(tmp_path: Path) -> FastAPI:
    return create_app(tmp_path / "web.db")


@pytest.fixture
def client(web_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(web_app) as test_client:
        yield test_client


@pytest.fixture
def web_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "env-web.db"
    monkeypatch.setenv("APARTMENT_BOOKING_DB", str(path))
    return path
