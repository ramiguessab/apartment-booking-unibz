"""Shared SQLite connection setup and schema for the split services.

Both API containers mount the same SQLite database file. The source tables
and the per-service projection/outbox tables live in that file, while each
service only touches its own tables in request paths.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS apartments (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL,
    address  TEXT NOT NULL,
    active   INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    revision INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    apartment_id INTEGER NOT NULL,
    start_date   TEXT NOT NULL,
    end_date     TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'cancelled')),
    revision     INTEGER NOT NULL DEFAULT 1,
    CHECK (start_date < end_date),
    FOREIGN KEY (apartment_id) REFERENCES apartments (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_bookings_apartment_dates
    ON bookings (apartment_id, status, start_date, end_date);

CREATE INDEX IF NOT EXISTS idx_bookings_status
    ON bookings (status);

CREATE TABLE IF NOT EXISTS apartments_outbox (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     TEXT NOT NULL UNIQUE,
    event_type   TEXT NOT NULL,
    aggregate_id INTEGER NOT NULL,
    revision     INTEGER NOT NULL,
    occurred_at  TEXT NOT NULL,
    payload      TEXT NOT NULL,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS bookings_outbox (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     TEXT NOT NULL UNIQUE,
    event_type   TEXT NOT NULL,
    aggregate_id INTEGER NOT NULL,
    revision     INTEGER NOT NULL,
    occurred_at  TEXT NOT NULL,
    payload      TEXT NOT NULL,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS bookings_projection (
    id           INTEGER PRIMARY KEY,
    apartment_id INTEGER NOT NULL,
    start_date   TEXT NOT NULL,
    end_date     TEXT NOT NULL,
    status       TEXT NOT NULL,
    revision     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bookings_projection_apartment
    ON bookings_projection (apartment_id, status, start_date, end_date);

CREATE TABLE IF NOT EXISTS apartments_projection (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    address  TEXT NOT NULL,
    active   INTEGER NOT NULL,
    revision INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS apartments_processed_events (
    event_id     TEXT PRIMARY KEY,
    processed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings_processed_events (
    event_id     TEXT PRIMARY KEY,
    processed_at TEXT NOT NULL
);
"""


def default_db_path() -> Path:
    """Return the database path, honouring ``APARTMENT_BOOKING_DB``."""
    configured = os.environ.get("APARTMENT_BOOKING_DB", "booking.db")
    return Path(configured).expanduser()


def _ensure_revision_column(
    connection: sqlite3.Connection, table: str, columns: set[str]
) -> None:
    if "revision" not in columns:
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN revision INTEGER NOT NULL DEFAULT 1"
        )


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open, configure, and migrate a SQLite connection."""
    database_path = Path(db_path)
    if str(database_path) != ":memory:":
        database_path = database_path.expanduser()
        database_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        str(database_path),
        timeout=10.0,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA foreign_keys = ON")
    if str(database_path) != ":memory:":
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
    connection.executescript(SCHEMA)

    # Upgrade databases created by earlier checkpoints in place.
    for table in ("apartments", "bookings"):
        columns = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})")
        }
        _ensure_revision_column(connection, table, columns)
    connection.commit()
    return connection
