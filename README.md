# Apartment Booking

[![Build and Test](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/build-and-test.yml/badge.svg)](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/build-and-test.yml)
[![Code Coverage](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/coverage.yml/badge.svg)](https://github.com/ramiguessab/apartment-booking-unibz/actions/workflows/coverage.yml)

Web application and resource-oriented REST API for the **apartment booking**
project case of the Continuous Integration and Delivery course. A static
HTML/CSS/JavaScript frontend is served behind a single **gateway**, and two
backend services (**apartments-api** and **bookings-api**) share a persistent
SQLite database and exchange integration events through **RabbitMQ**. Users
manage apartments, search availability, and manage bookings from the browser
or JSON API calls without command-line input. Data survives application and
container restarts.

![Apartment booking domain concept map](documentation/domain-concept-map.png)

The concept map and its regeneration instructions are in
[`documentation/domain-concept-map.md`](documentation/domain-concept-map.md).

## Architecture

```text
Browser
  └── http://localhost:8000  (the only published port)
        gateway (nginx)
          ├── /                    → web (static frontend nginx, internal)
          ├── /api/apartments*     → apartments-api:8000
          ├── /api/bookings*       → bookings-api:8000
          ├── /api, /health        → API index / gateway health
          ├── /openapi.json        → merged OpenAPI document
          └── /docs, /redoc        → FastAPI documentation UI

RabbitMQ (internal)
  ├── apartments.bookings queue  ← booking.* events
  └── bookings.apartments queue  ← apartment.* events

Shared SQLite volume booking-data:/data/booking.db
  ├── owned by apartments-api: apartments, outbox, bookings projection
  └── owned by bookings-api:   bookings, outbox, apartments projection
```

The frontend always calls relative `/api/...` URLs on the same origin and does
not know how the backend is split. Routing, service discovery, and internal
ports are hidden behind the gateway. The static frontend container no longer
proxies API traffic.

The two backend services own separate tables and request paths:

- **apartments-api** owns apartment CRUD and availability search. It keeps a
  local projection of bookings (dates/status) received through the queue for
  availability search and for rejecting removal of an apartment with active
  bookings.
- **bookings-api** owns booking CRUD, overlap checks, date changes, and
  cancellation. It keeps a local projection of apartments (name/address/active)
  updated through the queue for existence checks and booking responses.
- Both API containers mount the same SQLite volume (`/data/booking.db`).
  Connections use WAL mode, a busy timeout, and a per-row `revision` column.

### Message queue and consistency

- RabbitMQ is internal to the Compose network. Only the gateway publishes a
  host port.
- Integration events: `apartment.created`, `apartment.updated`,
  `apartment.deleted`, `booking.created`, `booking.updated`, and
  `booking.cancelled`.
- Each service writes source changes and an outbox row in the same SQLite
  transaction. A relay publishes pending outbox rows durably with publisher
  confirms; a background worker retries when RabbitMQ is temporarily down.
- Consumers apply events idempotently using per-service processed-event tables
  and revision ordering. Failed messages go to a dead-letter queue.
- On startup each service bootstraps its projection from the shared database
  and resynchronises after a broker reconnect, so existing data and missed
  publications converge.

Cross-service views are **eventually consistent**: creating an apartment and
immediately booking it, or cancelling a booking and immediately removing the
apartment, can briefly observe an older local projection. The API returns the
usual `404`/`409` responses until the event is consumed; retrying shortly
afterwards succeeds. Unit tests use a synchronous in-process event bus and the
Docker smoke test retries propagation checks.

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
- Docker Engine with Compose v2, for the full gateway + frontend + two API
  services + RabbitMQ stack
- Graphviz, only needed to regenerate the concept-map image

## Fresh checkout: start, use, and stop

### Full application with Docker Compose

```bash
# 1. Build and start gateway, frontend, both APIs, and RabbitMQ.
docker compose up --build -d

# 2. Check that the gateway is healthy.
curl http://localhost:8000/health
# {"status":"ok"}

# 3. Open the web application in a browser:
#    http://localhost:8000/

# 4. Stop the application (SQLite and RabbitMQ volumes are preserved).
docker compose down
```

The application is available through the gateway only:

| What | Address |
| --- | --- |
| Static web frontend | <http://localhost:8000/> |
| REST API | <http://localhost:8000/api/...> |
| Interactive API documentation | <http://localhost:8000/docs> |
| ReDoc | <http://localhost:8000/redoc> |
| OpenAPI JSON | <http://localhost:8000/openapi.json> |
| Health check | <http://localhost:8000/health> |

Docker Compose runs five services:

- `gateway` — nginx edge gateway published as `http://localhost:8000`. Routes
  static pages to `web`, `/api/apartments*` to `apartments-api`,
  `/api/bookings*` to `bookings-api`, serves the merged `/openapi.json`, and
  exposes the existing `/api` and `/health` contracts.
- `web` — internal nginx serving the static files in `frontend/` only.
- `apartments-api` — FastAPI apartments service on internal port 8000.
- `bookings-api` — FastAPI bookings service on internal port 8000.
- `rabbitmq` — internal RabbitMQ broker with durable queues and a persistent
  `rabbitmq-data` volume.

`common/` is a plain shared code package with no image of its own. Each
service has its own Dockerfile — `services/apartments/Dockerfile`,
`services/bookings/Dockerfile`, and `cli/Dockerfile` — that installs the locked
dependencies and copies the `common/` code alongside its own package. Both API
containers mount the shared `booking-data` volume at `/data`. The Compose
project is named `apartment-booking`; reset **all** data (including queued
broker state) with:

```bash
docker compose down -v
```

If images were built by an earlier revision, rebuild them so Compose does not
reuse stale layers (for example an old `web` nginx config):

```bash
docker compose up -d --build --remove-orphans
```

To run the retained CLI in its own image against the shared database volume:

```bash
docker compose run --rm cli apartment list
docker compose run --rm cli --help
```

The CLI service is behind the `cli` Compose profile, so it is not started by
`docker compose up`. The API container entrypoint starts as root only to make
the mounted `/data` directory writable, then runs as UID/GID 10001.

### Local development run

For the complete multi-service topology with the queue, use Docker Compose
above. For API-only local development, a single service can be started
directly from the repository root; it retries RabbitMQ in the background and
still serves reads/writes while its outbox queues pending events:

```bash
uv sync

# Terminal 1: apartments service
uv run uvicorn services.apartments.app:app --host 0.0.0.0 --port 8000

# Optional Terminal 2: bookings service on another port
uv run uvicorn services.bookings.app:app --host 0.0.0.0 --port 8001
```

### Local data location

By default SQLite uses `booking.db` in the current working directory. Override
it with:

```bash
export APARTMENT_BOOKING_DB=/path/to/booking.db
```

In Docker Compose, `APARTMENT_BOOKING_DB=/data/booking.db` is stored in the
persistent named volume. The broker URL is configured with
`APARTMENT_BOOKING_AMQP_URL` (Compose uses
`amqp://booking:booking@rabbitmq:5672/%2F`).

## Run the tests

```bash
uv sync
uv run pytest
```

The suite covers domain and service rules, the CLI, both split services and
their API contracts, the transactional outbox and event relay, idempotent
revision-ordered projections, RabbitMQ publisher/consumer adapters, gateway
routing configuration, static frontend/nginx contracts, persistence across app
instances, and merged OpenAPI completeness/parity. It currently has 99 tests.

## Continuous integration

Two GitHub Actions workflows run on every push and pull request:

- **Build and Test** ([`.github/workflows/build-and-test.yml`](.github/workflows/build-and-test.yml)):
  installs the locked dependencies, runs the unit-test suite, builds all
  Docker images with `docker compose --profile cli build`, starts the stack with
  `docker compose up -d --wait`, and runs
  [`scripts/smoke_test.py`](scripts/smoke_test.py) through the gateway. The
  smoke test exercises apartment/booking CRUD, conflict handling, availability
  search, the merged OpenAPI route, and queue propagation between both
  services. The pytest output and JUnit XML are uploaded as the `pytest-results`
  artifact and summarized in the workflow run summary.
- **Code Coverage** ([`.github/workflows/coverage.yml`](.github/workflows/coverage.yml)):
  runs the test suite with `pytest-cov` and fails if total statement coverage
  of the code in `common`, `services`, and `cli` drops below **95%**. The
  terminal report, XML, and HTML coverage report are uploaded as the
  `coverage-report` artifact and summarized in the workflow run summary.

Run the same checks locally:

```bash
uv sync
uv run pytest --junitxml=test-results.xml
uv run pytest --cov --cov-report=term-missing --cov-fail-under=95
docker compose --profile cli build
docker compose up -d --wait
python3 scripts/smoke_test.py
docker compose down -v
```

Workflow status is shown by the badges at the top of this README and under the
repository's **Actions** tab.

## Static frontend and gateway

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
- `default.conf` — internal nginx static serving (extensionless `/apartments`
  and `/bookings` routes), with no backend proxy.
- `Dockerfile` — builds the internal static web image.

[`gateway/default.conf`](gateway/default.conf) holds the edge routing rules and
[`gateway/Dockerfile`](gateway/Dockerfile) packages them with the merged
`documentation/openapi.json` contract.

All frontend requests use relative `/api/...` URLs, so the browser only knows
the gateway origin and no CORS configuration is required.

## REST API

Base URL: `http://localhost:8000/api` (through the gateway)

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

The public contract is documented with endpoint summaries, parameters, request
and response schemas, examples, and error responses:

- Committed merged specification: [`documentation/openapi.json`](documentation/openapi.json)
- Live merged specification: `http://localhost:8000/openapi.json`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

The two FastAPI services each generate their own schema; the export script
merges their paths and components into the public contract served by the
gateway. Regenerate the committed file after changing API routes or schemas:

```bash
uv run python documentation/scripts/export_openapi.py
```

The test suite asserts that `documentation/openapi.json` matches the merged
live schemas of both services.

## Retained command-line interface

The original Typer CLI remains available and shares the same service logic and
database. It wires both services together locally with an in-process event bus
so local CLI writes also keep projections consistent without requiring
RabbitMQ:

```bash
uv run python booking.py --help
uv run python booking.py apartment list
uv run python booking.py booking list
```

## Persistence

The shared SQLite schema is created/migrated automatically on first use:

- `apartments(id, name, address, active, revision)`
- `bookings(id, apartment_id, start_date, end_date, status, revision)`
- `apartments_outbox`, `bookings_outbox` — transactional event outboxes
- `bookings_projection`, `apartments_projection` — local event-fed copies
- `apartments_processed_events`, `bookings_processed_events` — consumer
  idempotency records

Dates are stored as ISO strings. Bookings reference apartments through a
foreign key, and only `active` bookings participate in overlap checks. Removing
an apartment is a soft delete so cancelled bookings remain auditable; active
bookings must be cancelled first. Existing checkpoint databases are upgraded
in place by adding the `revision` column where missing.

## Project structure

```text
booking.py                         Retained CLI entry point
common/                            Shared package (no Dockerfile)
  __init__.py
  app_common.py                    Shared error handlers, health, OpenAPI helpers
  database.py                      Shared SQLite schema, connection, migration
  domain.py                        Models, date validation, DateRange overlap
  errors.py                        User-facing exception types
  events.py                        Event envelope, local bus, outbox relay/worker
  rabbit.py                        RabbitMQ durable publisher and consumer
  runtime.py                       Per-service queue/outbox lifecycle wiring
  schemas.py                       Pydantic API schemas and examples
  openapi.py                       Generic merge of two OpenAPI documents
services/
  __init__.py
  apartments/                      Apartments package (code beside Dockerfile)
    Dockerfile                     Apartments API image (copies common + package)
    api.py                         /api/apartments endpoints
    app.py                         FastAPI apartments service factory
    dependencies.py                Per-request apartments store/service deps
    service.py                     Apartment use cases and validation
    store.py                       Apartments source, outbox, bookings projection
  bookings/                        Bookings package (code beside Dockerfile)
    Dockerfile                     Bookings API image (copies common + package)
    api.py                         /api/bookings endpoints
    app.py                         FastAPI bookings service factory
    dependencies.py                Per-request bookings store/service deps
    service.py                     Booking rules against apartment projection
    store.py                       Bookings source, outbox, apartments projection
cli/                               CLI package (code beside Dockerfile)
  Dockerfile                       CLI image (copies common + both packages)
  __init__.py
  cli.py                           Typer commands and table output
  service.py                       In-process composite facade for CLI/tests
  __main__.py                      `python -m cli`
frontend/
  index.html                       Landing page linking to apartments/bookings
  apartments.html                  Apartment and availability form page
  bookings.html                    Booking form and filter page
  common.js                        Shared fetch API and message helpers
  apartments.js                    Apartments page logic
  bookings.js                      Bookings page logic
  style.css                        Frontend styling
  default.conf                     Internal static nginx serving
  Dockerfile                       Static web image
gateway/
  default.conf                     Public nginx gateway routing rules
  Dockerfile                       Gateway image plus merged OpenAPI file
scripts/
  smoke_test.py                    End-to-end smoke test through the gateway
documentation/
  openapi.json                     Generated merged OpenAPI specification
  domain-concept-map.md            Concept definitions and relationships
  domain-concept-map.png           Generated picture (submission)
  domain-concept-map.svg           Generated vector version
  domain-concept-map.dot           Generated Graphviz source
  scripts/generate_concept_map.py  Small script that draws the map
  scripts/export_openapi.py        Exports merged documentation/openapi.json
tests/                             pytest suite (domain, services, queue, API, static)
docker-compose.yml                 Gateway + web + two APIs + RabbitMQ
docker-entrypoint.sh               Data-directory setup and privilege drop
```

## Assumptions

- The application is a single-user local web app; there is no authentication or
  user management yet.
- Past dates are accepted because the system is a general booking backend and
  course exercises may use fixed dates.
- Removing an apartment is a soft delete so cancelled bookings remain
  auditable. Active bookings must be cancelled first.
- Both backend services intentionally share the same SQLite database file as
  required by the checkpoint; SQLite WAL and busy timeouts handle concurrent
  container access on the local Docker volume.
- Cross-service projections are eventually consistent; propagation is normally
  near-instant on the local broker but is not part of the write transaction.
