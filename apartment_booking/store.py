"""SQLite persistence for apartments and bookings.

The store owns the schema and the SQL. Business validation and conflict
handling live in :mod:`apartment_booking.service`; the store only enforces
database-level invariants (foreign keys, status values, non-empty ranges).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date
from pathlib import Path

from .domain import Apartment, Booking, BookingStatus, DateRange

SCHEMA = """
CREATE TABLE IF NOT EXISTS apartments (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    address TEXT NOT NULL,
    active  INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    apartment_id INTEGER NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'cancelled')),
    CHECK (start_date < end_date),
    FOREIGN KEY (apartment_id) REFERENCES apartments (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_bookings_apartment_dates
    ON bookings (apartment_id, status, start_date, end_date);

CREATE INDEX IF NOT EXISTS idx_bookings_status
    ON bookings (status);
"""

_BOOKING_SELECT = """
SELECT
    b.id,
    b.apartment_id,
    a.name AS apartment_name,
    b.start_date,
    b.end_date,
    b.status
FROM bookings AS b
JOIN apartments AS a ON a.id = b.apartment_id
"""


def default_db_path() -> Path:
    """Return the database path, honouring ``APARTMENT_BOOKING_DB``."""
    configured = os.environ.get("APARTMENT_BOOKING_DB", "booking.db")
    return Path(configured).expanduser()


def _apartment(row: sqlite3.Row) -> Apartment:
    return Apartment(
        id=row["id"],
        name=row["name"],
        address=row["address"],
        active=bool(row["active"]),
    )


def _booking(row: sqlite3.Row) -> Booking:
    return Booking(
        id=row["id"],
        apartment_id=row["apartment_id"],
        apartment_name=row["apartment_name"],
        start_date=date.fromisoformat(row["start_date"]),
        end_date=date.fromisoformat(row["end_date"]),
        status=BookingStatus(row["status"]),
    )


class Store:
    """A small repository around a SQLite database."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path = self.db_path.expanduser()
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(SCHEMA)
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Apartments
    # ------------------------------------------------------------------
    def list_apartments(self) -> list[Apartment]:
        rows = self._connection.execute(
            """
            SELECT id, name, address, active
            FROM apartments
            WHERE active = 1
            ORDER BY id
            """
        ).fetchall()
        return [_apartment(row) for row in rows]

    def get_apartment(
        self, apartment_id: int, *, include_inactive: bool = False
    ) -> Apartment | None:
        query = "SELECT id, name, address, active FROM apartments WHERE id = ?"
        params: list[object] = [apartment_id]
        if not include_inactive:
            query += " AND active = 1"
        row = self._connection.execute(query, params).fetchone()
        return _apartment(row) if row is not None else None

    def add_apartment(self, name: str, address: str) -> Apartment:
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO apartments (name, address) VALUES (?, ?)",
                (name, address),
            )
        apartment = self.get_apartment(int(cursor.lastrowid))
        assert apartment is not None
        return apartment

    def update_apartment(
        self,
        apartment_id: int,
        *,
        name: str | None = None,
        address: str | None = None,
    ) -> Apartment | None:
        fields: list[str] = []
        values: list[object] = []
        if name is not None:
            fields.append("name = ?")
            values.append(name)
        if address is not None:
            fields.append("address = ?")
            values.append(address)
        if not fields:
            return self.get_apartment(apartment_id)

        values.append(apartment_id)
        with self._connection:
            cursor = self._connection.execute(
                f"UPDATE apartments SET {', '.join(fields)} "
                "WHERE id = ? AND active = 1",
                values,
            )
        if cursor.rowcount == 0:
            return None
        return self.get_apartment(apartment_id)

    def remove_apartment(self, apartment_id: int) -> bool:
        """Soft-delete an apartment so its booking history stays readable."""
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE apartments SET active = 0 WHERE id = ? AND active = 1",
                (apartment_id,),
            )
        return cursor.rowcount > 0

    def has_active_bookings(self, apartment_id: int) -> bool:
        row = self._connection.execute(
            """
            SELECT 1
            FROM bookings
            WHERE apartment_id = ? AND status = ?
            LIMIT 1
            """,
            (apartment_id, BookingStatus.ACTIVE.value),
        ).fetchone()
        return row is not None

    # ------------------------------------------------------------------
    # Bookings
    # ------------------------------------------------------------------
    def get_booking(self, booking_id: int) -> Booking | None:
        row = self._connection.execute(
            _BOOKING_SELECT + " WHERE b.id = ?", (booking_id,)
        ).fetchone()
        return _booking(row) if row is not None else None

    def list_bookings(
        self,
        *,
        apartment_id: int | None = None,
        status: BookingStatus | None = None,
    ) -> list[Booking]:
        conditions: list[str] = []
        params: list[object] = []
        if apartment_id is not None:
            conditions.append("b.apartment_id = ?")
            params.append(apartment_id)
        if status is not None:
            conditions.append("b.status = ?")
            params.append(status.value)

        query = _BOOKING_SELECT
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY b.start_date, b.id"

        rows = self._connection.execute(query, params).fetchall()
        return [_booking(row) for row in rows]

    def add_booking(
        self, apartment_id: int, date_range: DateRange
    ) -> Booking:
        with self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO bookings (apartment_id, start_date, end_date, status)
                VALUES (?, ?, ?, ?)
                """,
                (
                    apartment_id,
                    date_range.start.isoformat(),
                    date_range.end.isoformat(),
                    BookingStatus.ACTIVE.value,
                ),
            )
        booking = self.get_booking(int(cursor.lastrowid))
        assert booking is not None
        return booking

    def update_booking_dates(
        self, booking_id: int, date_range: DateRange
    ) -> Booking | None:
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE bookings
                SET start_date = ?, end_date = ?
                WHERE id = ? AND status = ?
                """,
                (
                    date_range.start.isoformat(),
                    date_range.end.isoformat(),
                    booking_id,
                    BookingStatus.ACTIVE.value,
                ),
            )
        if cursor.rowcount == 0:
            return None
        return self.get_booking(booking_id)

    def cancel_booking(self, booking_id: int) -> Booking | None:
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE bookings SET status = ? WHERE id = ? AND status = ?",
                (
                    BookingStatus.CANCELLED.value,
                    booking_id,
                    BookingStatus.ACTIVE.value,
                ),
            )
        if cursor.rowcount == 0:
            return None
        return self.get_booking(booking_id)

    def find_overlapping_booking(
        self,
        apartment_id: int,
        date_range: DateRange,
        *,
        exclude_booking_id: int | None = None,
    ) -> Booking | None:
        query = _BOOKING_SELECT + """
            WHERE b.apartment_id = ?
              AND b.status = ?
              AND b.start_date < ?
              AND b.end_date > ?
        """
        params: list[object] = [
            apartment_id,
            BookingStatus.ACTIVE.value,
            date_range.end.isoformat(),
            date_range.start.isoformat(),
        ]
        if exclude_booking_id is not None:
            query += " AND b.id <> ?"
            params.append(exclude_booking_id)
        query += " ORDER BY b.start_date, b.id LIMIT 1"

        row = self._connection.execute(query, params).fetchone()
        return _booking(row) if row is not None else None

    def list_available_apartments(
        self, date_range: DateRange
    ) -> list[Apartment]:
        rows = self._connection.execute(
            """
            SELECT a.id, a.name, a.address, a.active
            FROM apartments AS a
            WHERE a.active = 1
              AND NOT EXISTS (
                  SELECT 1
                  FROM bookings AS b
                  WHERE b.apartment_id = a.id
                    AND b.status = ?
                    AND b.start_date < ?
                    AND b.end_date > ?
              )
            ORDER BY a.name COLLATE NOCASE, a.id
            """,
            (
                BookingStatus.ACTIVE.value,
                date_range.end.isoformat(),
                date_range.start.isoformat(),
            ),
        ).fetchall()
        return [_apartment(row) for row in rows]
