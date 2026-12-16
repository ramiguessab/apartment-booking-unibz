# Apartment Booking

[![Build and Test](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/build-and-test.yml/badge.svg)](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/build-and-test.yml)
[![Code Coverage](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/coverage.yml/badge.svg)](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/coverage.yml)

Web application and resource-oriented REST API for the **apartment booking**
project case of the Continuous Integration and Delivery course. A static
HTML/CSS/JavaScript frontend served by nginx calls the FastAPI REST API, so
users manage apartments, search availability, and manage bookings from the
browser or JSON API calls without command-line input. Data is stored in SQLite
and survives application and container restarts.

![Apartment booking domain concept map](documentation/domain-concept-map.png)

The concept map and its regeneration instructions are in
[`documentation/domain-concept-map.md`](documentation/domain-concept-map.md).

## User stories

- As a user, I want to **add, update, remove, and view apartments** so that the
  available places are current.
- As a user, I want to **create, view, change, and cancel bookings** so that I
  can manage my stay.
- As a user, I want to **search for apartments available during a date range**
  so that I can find a place to book.
- The system **prevents overlapping bookings**, so an apartment is not booked
  by two people for the same dates.

## Requirements

- Python **3.14** (pinned in `.python-version`)
- [uv](https://docs.astral.sh/uv/) for dependency management
- SQLite, included in the Python standard library
- Docker Engine with Compose v2, for the full static-frontend + nginx + API stack
- Graphviz, only needed to regenerate the concept-map image

## Fresh checkout: start, use, and stop

### Full application with Docker Compose

```bash
# 1. Build and start the API and nginx static frontend in the background.
docker compose up --build -d

# 2. Check that it is healthy.
curl http://localhost:8000/health
# {"status":"ok"}

# 3. Open the web application in a browser:
#    http://localhost:8000/

# 4. Stop the application (the SQLite volume is preserved).
docker compose down
```

The application is available at:

| What | Address |
| --- | --- |
| Static web frontend | <http://localhost:8000/> |
| REST API | <http://localhost:8000/api/...> |
| Interactive API documentation | <http://localhost:8000/docs> |
| ReDoc | <http://localhost:8000/redoc> |
| OpenAPI JSON | <http://localhost:8000/openapi.json> |
| Health check | <http://localhost:8000/health> |

Docker Compose runs two services:

- `web` — nginx serving the static files in `frontend/` on port 80, published
  as `http://localhost:8000`, and reverse-proxying `/api/`, `/health`,
  `/openapi.json`, `/docs`, and `/redoc` to the API service.
- `api` — the FastAPI application on internal port 8000 with the persistent
  SQLite volume `booking-data:/data`.

The Compose project is named `apartment-booking`; its data volume is
`apartment-booking_booking-data`. Reset all data with:

```bash
docker compose down -v
```

To run a one-off command (for example the retained CLI) in the same API image
and volume:

```bash
docker compose run --rm api python booking.py --help
```

The API container entrypoint starts as root only to make the mounted `/data`
directory writable, then runs as UID/GID 10001.

### API-only local run (development)

```bash
# Install locked dependencies and development tools.
uv sync

# Start just the FastAPI API on port 8000.
uv run uvicorn apartment_booking.web:app --host 0.0.0.0 --port 8000

# Stop it with Ctrl+C.
```

This serves the REST API, `/docs`, `/redoc`, and `/openapi.json` directly at
`http://localhost:8000`. Use Docker Compose above to run the browser frontend
through nginx.

### Local data location

By default SQLite uses `booking.db` in the current working directory. Override
it with:

```bash
export APARTMENT_BOOKING_DB=/path/to/booking.db
```

In Docker Compose, `APARTMENT_BOOKING_DB=/data/booking.db` is stored in the
persistent named volume.

## Run the tests

```bash
uv sync
uv run pytest
```

The suite covers the domain and service rules, the CLI, the JSON REST API,
static frontend/nginx contract checks, persistence across app instances, and
OpenAPI specification completeness/parity. It currently has 81 tests.

## Continuous integration

Two GitHub Actions workflows run on every push and pull request:

- **Build and Test** ([`.github/workflows/build-and-test.yml`](.github/workflows/build-and-test.yml)):
  installs the locked dependencies, runs the unit-test suite, builds both
  Docker images with `docker compose build`, and smoke-tests the running stack.
  The pytest output and JUnit XML are uploaded as the `pytest-results`
  artifact and summarized in the workflow run summary.
- **Code Coverage** ([`.github/workflows/coverage.yml`](.github/workflows/coverage.yml)):
  runs the test suite with `pytest-cov` and fails if total statement coverage
  of `apartment_booking` drops below **95%**. The terminal report, XML, and HTML
  coverage report are uploaded as the `coverage-report` artifact and
  summarized in the workflow run summary.

Run the same checks locally:

```bash
uv sync
uv run pytest --junitxml=test-results.xml
uv run pytest --cov=apartment_booking --cov-report=term-missing --cov-fail-under=95
docker compose build
```

Workflow status is shown by the badges at the top of this README and under the
repository's **Actions** tab.

## Static frontend

The browser UI lives in [`frontend/`](frontend/) as plain static files, with no
JavaScript framework or build step. Apartments and bookings are separate pages:

- `/` (`index.html`) — landing page linking to both workflows.
- `/apartments` (`apartments.html`) — apartments, availability search, add,
  edit, and remove.
- `/bookings` (`bookings.html`) — bookings, filters, create, change dates, and
  cancel.
- `apartments.js` / `bookings.js` — page-specific REST API calls using
  `fetch()`.
- `common.js` — shared API/error helpers.
- `style.css` — page styling.
- `default.conf` — nginx static serving (extensionless `/apartments` and
  `/bookings` routes) and `/api/` reverse proxy.
- `Dockerfile` — builds the nginx image.

Supported workflows:

- List apartments, search availability by date range, add, edit, and remove
  apartments.
- List/filter bookings, create bookings, change dates, and cancel bookings.
- API validation and conflict errors (for example overlapping bookings or
  removing an apartment with active bookings) are displayed directly in the
  page.

All requests use relative `/api/...` URLs, so nginx serves the frontend and API
from the same origin and no CORS configuration is required.

## REST API

Base URL: `http://localhost:8000/api`

`GET /api` (and `/api/`) returns a JSON index with the API name, version,
documentation links, and resource paths:

```json
{
  "name": "Apartment Booking API",
  "version": "1.0.0",
  "documentation": "/docs",
  "openapi": "/openapi.json",
  "resources": {
    "apartments": "/api/apartments",
    "bookings": "/api/bookings"
  }
}
```

| Method | URL | Purpose | Success | Errors |
| --- | --- | --- | --- | --- |
| `GET` | `/api/apartments` | List active apartments. Optional paired `available_from` and `available_to` query parameters filter by availability. | `200` | `400` invalid/partial dates |
| `POST` | `/api/apartments` | Create apartment from `{name, address}`. | `201` + `Location` | `400` validation |
| `GET` | `/api/apartments/{apartment_id}` | View one active apartment. | `200` | `400`, `404` |
| `PATCH` | `/api/apartments/{apartment_id}` | Update `name` and/or `address`. At least one field is required. | `200` | `400`, `404` |
| `DELETE` | `/api/apartments/{apartment_id}` | Remove an apartment. | `204` | `400`, `404`, `409` active bookings |
| `GET` | `/api/bookings` | List bookings. Optional query parameters `apartment_id` and `status=active\|cancelled\|all` (default `all`). | `200` | `400`, `404` unknown apartment filter |
| `POST` | `/api/bookings` | Create booking from `{apartment_id, start_date, end_date}`. | `201` + `Location` | `400`, `404`, `409` overlap |
| `GET` | `/api/bookings/{booking_id}` | View one booking. | `200` | `400`, `404` |
| `PATCH` | `/api/bookings/{booking_id}` | Change `start_date` and/or `end_date` of an active booking. | `200` | `400`, `404`, `409` overlap/cancelled |
| `POST` | `/api/bookings/{booking_id}/cancel` | Cancel an active booking and keep it for history. | `200` | `400`, `404`, `409` already cancelled |

Dates use the strict `YYYY-MM-DD` format. Ranges are **half-open**:
`2026-07-01` to `2026-07-10` covers the nights of 1–9 July, so another booking
may start on 10 July.

Example responses:

```json
{
  "id": 1,
  "name": "Sunny Loft",
  "address": "Via Roma 1, Bolzano"
}
```

```json
{
  "id": 1,
  "apartment_id": 1,
  "apartment_name": "Sunny Loft",
  "start_date": "2026-07-01",
  "end_date": "2026-07-10",
  "status": "active"
}
```

### Errors

Errors use one JSON envelope:

```json
{
  "error": {
    "code": "conflict",
    "message": "Apartment 1 is already booked from 2026-07-01 to 2026-07-10 (booking 1)."
  }
}
```

- `400` — `validation_error`: invalid/blank fields, bad date format, invalid
  range, invalid status/filter, malformed or schema-invalid JSON.
- `404` — `not_found`: apartment or booking does not exist.
- `409` — `conflict`: overlapping active booking, removing an apartment with
  active bookings, changing/cancelling a cancelled booking.

### Try the API with curl

```bash
# Add two apartments.
curl -i -X POST http://localhost:8000/api/apartments \
  -H 'Content-Type: application/json' \
  -d '{"name":"Sunny Loft","address":"Via Roma 1, Bolzano"}'
curl -i -X POST http://localhost:8000/api/apartments \
  -H 'Content-Type: application/json' \
  -d '{"name":"Mountain View","address":"Via Dolomiti 7, Bolzano"}'

# List apartments.
curl http://localhost:8000/api/apartments

# Book apartment 1 for a week.
curl -i -X POST http://localhost:8000/api/bookings \
  -H 'Content-Type: application/json' \
  -d '{"apartment_id":1,"start_date":"2026-07-01","end_date":"2026-07-10"}'

# Attempt to double-book: returns 409 with the conflict envelope.
curl -i -X POST http://localhost:8000/api/bookings \
  -H 'Content-Type: application/json' \
  -d '{"apartment_id":1,"start_date":"2026-07-09","end_date":"2026-07-12"}'

# Search availability during an overlapping range.
curl 'http://localhost:8000/api/apartments?available_from=2026-07-05&available_to=2026-07-08'

# Update an apartment and change a booking.
curl -X PATCH http://localhost:8000/api/apartments/1 \
  -H 'Content-Type: application/json' \
  -d '{"name":"Sunny Studio"}'
curl -X PATCH http://localhost:8000/api/bookings/1 \
  -H 'Content-Type: application/json' \
  -d '{"end_date":"2026-07-12"}'

# Cancel a booking, then remove an apartment with no active bookings.
curl -X POST http://localhost:8000/api/bookings/1/cancel
curl -i -X DELETE http://localhost:8000/api/apartments/1
```

## OpenAPI specification

The API contract is documented with endpoint summaries, parameters, request
and response schemas, examples, and error responses:

- Committed specification: [`documentation/openapi.json`](documentation/openapi.json)
- Live specification: `http://localhost:8000/openapi.json`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

Regenerate the committed file after changing API routes or schemas:

```bash
uv run python documentation/scripts/export_openapi.py
```

The test suite asserts that `documentation/openapi.json` matches the live app
schema.

## Retained command-line interface

The original Typer CLI remains available and shares the same service layer and
database:

```bash
uv run python booking.py --help
uv run python booking.py apartment list
uv run python booking.py booking list
```

## Persistence

The SQLite schema is created automatically on first use:

- `apartments(id, name, address, active)`
- `bookings(id, apartment_id, start_date, end_date, status)`

Dates are stored as ISO strings. Bookings reference apartments through a
foreign key, and only `active` bookings participate in overlap checks. Removing
an apartment is a soft delete so cancelled bookings remain auditable; active
bookings must be cancelled first.

## Project structure

```text
booking.py                         Retained CLI entry point
apartment_booking/
  api.py                           Resource-oriented JSON REST endpoints
  web.py                           FastAPI app factory, error handlers, health
  schemas.py                       Pydantic API schemas and examples
  dependencies.py                  Per-request SQLite service dependency
  cli.py                           Typer commands and table output
  domain.py                        Models, date validation, DateRange overlap
  errors.py                        User-facing exception types
  service.py                       Use cases and business rules
  store.py                         SQLite schema and queries
frontend/
  index.html                       Landing page linking to apartments/bookings
  apartments.html                  Apartment and availability form page
  bookings.html                    Booking form and filter page
  common.js                        Shared fetch API and message helpers
  apartments.js                    Apartments page logic
  bookings.js                      Bookings page logic
  style.css                        Frontend styling
  default.conf                     nginx static serving + API reverse proxy
  Dockerfile                       nginx image for the static frontend
documentation/
  openapi.json                     Generated OpenAPI specification
  domain-concept-map.md            Concept definitions and relationships
  domain-concept-map.png           Generated picture (submission)
  domain-concept-map.svg           Generated vector version
  domain-concept-map.dot           Generated Graphviz source
  scripts/generate_concept_map.py  Small script that draws the map
  scripts/export_openapi.py        Exports documentation/openapi.json
tests/                             pytest suite (domain, service, CLI, API, static)
Dockerfile                         API image: Python 3.14 + locked dependencies
docker-compose.yml                 nginx web service + FastAPI api service + SQLite volume
docker-entrypoint.sh               Data-directory setup and privilege drop
```

## Assumptions

- The application is a single-user local web app; there is no authentication or
  user management yet.
- Past dates are accepted because the system is a general booking backend and
  course exercises may use fixed dates.
- Removing an apartment is a soft delete so cancelled bookings remain
  auditable. Active bookings must be cancelled first.
