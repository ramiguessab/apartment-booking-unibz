"""FastAPI dependencies for opening per-request apartments service stores."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from fastapi import Request

from common.database import default_db_path

from .service import ApartmentsService
from .store import ApartmentsStore


def resolve_db_path(configured: Path | None) -> Path:
    return configured if configured is not None else default_db_path()


def _request_db_path(request: Request) -> Path:
    return resolve_db_path(getattr(request.app.state, "db_path", None))


def get_apartments_service(request: Request) -> Iterator[ApartmentsService]:
    store = ApartmentsStore(_request_db_path(request))
    try:
        yield ApartmentsService(
            store, on_change=getattr(request.app.state, "on_change", None)
        )
    finally:
        store.close()
