"""Shared FastAPI dependencies for opening a per-request service."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from fastapi import Request

from .service import BookingService
from .store import Store, default_db_path


def get_service(request: Request) -> Iterator[BookingService]:
    configured = getattr(request.app.state, "db_path", None)
    db_path: Path = configured if configured is not None else default_db_path()
    store = Store(db_path)
    try:
        yield BookingService(store)
    finally:
        store.close()
