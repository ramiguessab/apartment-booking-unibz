"""Shared FastAPI error handling, OpenAPI normalisation, and system routes."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .errors import ConflictError, NotFoundError, ValidationError
from .schemas import ApiIndexResponse, HealthResponse

API_TITLE = "Apartment Booking API"
API_VERSION = "1.0.0"
API_DESCRIPTION = (
    "Resource-oriented REST API for managing apartments and bookings, "
    "including availability search with half-open date ranges."
)


def error_payload(code: str, message: str) -> dict[str, object]:
    return {"error": {"code": code, "message": message}}


def _validation_message(error: RequestValidationError) -> str:
    messages: list[str] = []
    for item in error.errors():
        location = [
            str(part)
            for part in item.get("loc", ())
            if part not in ("body", "query", "path", "header")
        ]
        field = ".".join(location) or "request"
        messages.append(f"{field}: {item.get('msg', 'Invalid value')}")
    return "Invalid request: " + "; ".join(messages)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ValidationError)
    async def domain_validation_handler(
        request: Request, exc: ValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_payload("validation_error", str(exc)),
        )

    @app.exception_handler(NotFoundError)
    async def not_found_handler(
        request: Request, exc: NotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=error_payload("not_found", str(exc)),
        )

    @app.exception_handler(ConflictError)
    async def conflict_handler(
        request: Request, exc: ConflictError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=error_payload("conflict", str(exc)),
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_payload(
                "validation_error", _validation_message(exc)
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(code, str(exc.detail)),
        )


def configure_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        # Request validation errors are normalised to 400 by the handlers
        # above, so FastAPI's default 422 responses must not appear.
        normalized_paths: dict[str, dict] = {}
        for path, path_item in schema.get("paths", {}).items():
            normalized = (
                path[:-1]
                if path != "/" and path.endswith("/")
                else path
            )
            for operation in path_item.values():
                if isinstance(operation, dict):
                    operation.get("responses", {}).pop("422", None)
            normalized_paths[normalized] = path_item
        schema["paths"] = normalized_paths
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


def add_health_route(app: FastAPI) -> None:
    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
        summary="Health check",
    )
    def health() -> HealthResponse:
        return HealthResponse(status="ok")


def add_api_index_route(app: FastAPI) -> None:
    @app.get(
        "/api",
        response_model=ApiIndexResponse,
        tags=["system"],
        summary="API index",
        description="Return API metadata and links to the main resources.",
    )
    def api_index() -> ApiIndexResponse:
        return ApiIndexResponse(
            name=API_TITLE,
            version=API_VERSION,
            documentation="/docs",
            openapi="/openapi.json",
            resources={
                "apartments": "/api/apartments",
                "bookings": "/api/bookings",
            },
        )

    @app.get(
        "/api/",
        response_model=ApiIndexResponse,
        include_in_schema=False,
    )
    def api_index_slash() -> ApiIndexResponse:
        return api_index()
