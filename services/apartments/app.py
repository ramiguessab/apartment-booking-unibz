"""FastAPI application for the apartments service."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from common.app_common import (
    API_DESCRIPTION,
    API_TITLE,
    API_VERSION,
    add_api_index_route,
    add_health_route,
    configure_openapi,
    register_exception_handlers,
)
from common.events import BOOKING_EVENT_TYPES, EventPublisher
from common.runtime import EventRuntime

from .api import router as apartments_router
from .dependencies import resolve_db_path
from .store import ApartmentsStore

QUEUE_NAME = "apartments.bookings"
ROUTING_KEYS = tuple(sorted(BOOKING_EVENT_TYPES))


def _make_runtime(db_path: str | Path, bus: EventPublisher | None) -> EventRuntime:
    return EventRuntime(
        db_path,
        store_factory=ApartmentsStore,
        apply_method="apply_booking_event",
        sync_method="sync_bookings_projection_from_source",
        queue_name=QUEUE_NAME,
        routing_keys=ROUTING_KEYS,
        bus=bus,
    )


def create_app(
    db_path: str | Path | None = None,
    *,
    bus: EventPublisher | None = None,
) -> FastAPI:
    configured_path = (
        Path(db_path).expanduser() if db_path is not None else None
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if application.state.runtime is not None:
            yield
            return
        runtime = _make_runtime(
            resolve_db_path(configured_path), bus
        )
        runtime.start()
        application.state.runtime = runtime
        application.state.on_change = runtime.on_change
        try:
            yield
        finally:
            runtime.stop()

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        description=API_DESCRIPTION,
        lifespan=lifespan,
    )
    app.state.db_path = configured_path
    app.state.runtime = None
    app.state.on_change = None
    register_exception_handlers(app)
    app.include_router(apartments_router)
    add_api_index_route(app)
    add_health_route(app)
    configure_openapi(app)

    if bus is not None:
        runtime = _make_runtime(resolve_db_path(configured_path), bus)
        runtime.start()
        app.state.runtime = runtime
        app.state.on_change = runtime.on_change

    return app


app = create_app()
