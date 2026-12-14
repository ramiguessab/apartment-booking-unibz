# Apartment Booking

Backend-only implementation of the **apartment booking** project case for the
Continuous Integration and Delivery course. The API is a command-line interface
(no graphical user interface) and data is stored in SQLite, so it survives
application restarts.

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
- Graphviz, only needed to regenerate the concept-map image
- Docker Engine with Compose v2, only needed for the container workflow

## Setup

```bash
uv sync
```

This creates `.venv` and installs Typer plus the development dependencies
(pytest).

## Quick start

The entry point is `booking.py` at the repository root. Run it with
`uv run python booking.py ...` (or activate `.venv` and use
`python booking.py ...`).

```bash
# Show the top-level command groups.
uv run python booking.py --help

# Add two apartments.
uv run python booking.py apartment add \
  --name "Sunny Loft" --address "Via Roma 1, Bolzano"
uv run python booking.py apartment add \
  --name "Mountain View" --address "Via Dolomiti 7, Bolzano"

uv run python booking.py apartment list

# Book the first apartment for a week.
uv run python booking.py booking create \
  --apartment 1 --from 2026-07-01 --to 2026-07-10

# Search for a free apartment during an overlapping range.
uv run python booking.py apartment search \
  --from 2026-07-05 --to 2026-07-08

# Try to double-book: this exits with code 1 and an explanatory error.
uv run python booking.py booking create \
  --apartment 1 --from 2026-07-09 --to 2026-07-12
```

Example output:

```text
$ python booking.py apartment list
ID  NAME           ADDRESS
--  -------------  -----------------------
1   Sunny Loft     Via Roma 1, Bolzano
2   Mountain View  Via Dolomiti 7, Bolzano

$ python booking.py booking list
ID  APARTMENT       FROM        TO          STATUS
--  --------------  ----------  ----------  ------
1   1 (Sunny Loft)  2026-07-01  2026-07-10  active
```

## Docker

The image installs the locked dependencies with uv and runs the same CLI. The
SQLite database is stored in a named volume, so it survives one-off containers.

```bash
# Build the image.
docker compose build

# Run any command from the reference below.
docker compose run --rm booking --help
docker compose run --rm booking apartment add \
  --name "Sunny Loft" --address "Via Roma 1, Bolzano"
docker compose run --rm booking apartment list
docker compose run --rm booking booking create \
  --apartment 1 --from 2026-07-01 --to 2026-07-10
```

The Compose project is named `apartment-booking`, and its data volume is
`apartment-booking_booking-data`. Reset the database with:

```bash
docker compose down -v
```

The entrypoint starts as root only to make the mounted data directory writable,
then runs the CLI as UID/GID 10001. To use a host directory instead of the named
volume, mount it explicitly:

```bash
mkdir -p data
docker compose run --rm -v "$PWD/data:/data" booking apartment list
```

Without Compose:

```bash
docker build -t apartment-booking .
docker run --rm -v apartment-booking-data:/data apartment-booking --help
```

## Command reference

All commands are grouped under `apartment` and `booking`.

### Apartments

| Command | Description |
| --- | --- |
| `apartment list` | List all apartments that are currently available in the catalogue. |
| `apartment add --name NAME --address ADDRESS` | Add an apartment. |
| `apartment update ID [--name NAME] [--address ADDRESS]` | Update one or both fields. At least one option is required. |
| `apartment remove ID` | Remove an apartment. Refused while it has active bookings. |
| `apartment search --from DATE --to DATE` | List apartments with no active booking overlapping the range. |

### Bookings

| Command | Description |
| --- | --- |
| `booking list [--apartment ID] [--status active\|cancelled\|all]` | List bookings; `--status` defaults to `all`. |
| `booking create --apartment ID --from DATE --to DATE` | Create a booking. Rejects overlaps with active bookings. |
| `booking change ID [--from DATE] [--to DATE]` | Change one or both dates of an active booking. |
| `booking cancel ID` | Cancel an active booking and keep it for history. |

Dates use the strict `YYYY-MM-DD` format. The date range is **half-open**:
`--from 2026-07-01 --to 2026-07-10` covers the nights of 1–9 July, so another
booking may start on 10 July.

### Exit codes and errors

- `0` — success.
- `1` — a domain error: unknown ID, invalid input, overlap, or an operation
  that is not allowed in the current state. A message is written to stderr.
- `2` — a command-line usage error (for example, a missing required option).

## Persistence

The application uses a SQLite database. By default it is `booking.db` in the
current working directory. Override the location with an environment variable:

```bash
export APARTMENT_BOOKING_DB=/path/to/booking.db
```

The schema is created automatically on first use:

- `apartments(id, name, address, active)`
- `bookings(id, apartment_id, start_date, end_date, status)`

Dates are stored as ISO strings. Bookings reference apartments through a
foreign key, and only `active` bookings participate in overlap checks.

## Tests

```bash
uv run pytest
```

The suite covers the domain rules, apartment and booking use cases, availability
search, and the CLI (exit codes, error messages, and output). It currently has
61 tests.

## Project structure

```text
booking.py                         CLI entry point
apartment_booking/
  cli.py                           Typer commands and table output
  domain.py                        Models, date validation, DateRange overlap
  errors.py                        User-facing exception types
  service.py                       Use cases and business rules
  store.py                         SQLite schema and queries
documentation/
  domain-concept-map.md            Concept definitions and relationships
  domain-concept-map.png           Generated picture (submission)
  domain-concept-map.svg           Generated vector version
  domain-concept-map.dot           Generated Graphviz source
  scripts/generate_concept_map.py  Small script that draws the map
tests/                             pytest suite
Dockerfile                         Python 3.14 + locked dependencies
docker-compose.yml                 CLI service with a persistent SQLite volume
docker-entrypoint.sh               Data-directory setup and privilege drop
```

## Assumptions

- The application is a single-user local backend; there is no authentication or
  user management yet.
- Past dates are accepted because the system is a general booking backend and
  the course exercises may use fixed dates.
- Removing an apartment is a soft delete so cancelled bookings remain
  auditable. Active bookings must be cancelled first.
