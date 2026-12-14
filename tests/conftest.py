from __future__ import annotations

from pathlib import Path

import pytest

from apartment_booking.service import BookingService
from apartment_booking.store import Store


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
