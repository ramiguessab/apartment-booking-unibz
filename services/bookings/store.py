"""Persistence owned by the bookings service."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date
from pathlib import Path

from common.database import connect
from common.domain import Apartment, Booking, BookingStatus, DateRange
from common.events import APARTMENT_EVENT_TYPES, Event, utc_now

_BOOKING_SELECT = """
SELECT
    b.id,
    b.apartment_id,
    a.name AS apartment_name,
    b.start_date,
    b.end_date,
    b.status
FROM bookings AS b
JOIN apartments_projection AS a ON a.id = b.apartment_id
"""

_BOOKING_COLUMNS = (
    "id, apartment_id, start_date, end_date, status, revision"
)


def _append_outbox(
    connection: sqlite3.Connection,
    *,
    event_type: str,
    aggregate_id: int,
    revision: int,
    payload: dict[str, object],
) -> None:
    connection.execute(
        """
        INSERT INTO bookings_outbox
            (event_id, event_type, aggregate_id, revision, occurred_at, payload)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            uuid.uuid4().hex,
            event_type,
            aggregate_id,
            revision,
            utc_now(),
            json.dumps(payload, separators=(",", ":"), sort_keys=True),
        ),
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


class BookingsStore:
    """Bookings source of truth, outbox, and apartments read projection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._connection = connect(self.db_path)

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> BookingsStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Apartments projection
    # ------------------------------------------------------------------
    def get_apartment(
        self, apartment_id: int, *, include_inactive: bool = False
    ) -> Apartment | None:
        query = (
            "SELECT id, name, address, active "
            "FROM apartments_projection WHERE id = ?"
        )
        if not include_inactive:
            query += " AND active = 1"
        row = self._connection.execute(query, (apartment_id,)).fetchone()
        if row is None:
            return None
        return Apartment(
            id=row["id"],
            name=row["name"],
            address=row["address"],
            active=bool(row["active"]),
        )

    def apply_apartment_event(self, event: Event) -> bool:
        """Apply one apartment event idempotently and in revision order."""
        if event.event_type not in APARTMENT_EVENT_TYPES:
            return False
        payload = event.payload
        with self._connection:
            inserted = self._connection.execute(
                """
                INSERT OR IGNORE INTO bookings_processed_events
                    (event_id, processed_at)
                VALUES (?, ?)
                """,
                (event.event_id, utc_now()),
            )
            if inserted.rowcount == 0:
                return False
            self._connection.execute(
                """
                INSERT INTO apartments_projection
                    (id, name, address, active, revision)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    address = excluded.address,
                    active = excluded.active,
                    revision = excluded.revision
                WHERE excluded.revision > apartments_projection.revision
                """,
                (
                    int(payload["id"]),
                    str(payload["name"]),
                    str(payload["address"]),
                    1 if bool(payload["active"]) else 0,
                    int(payload["revision"]),
                ),
            )
        return True

    def sync_apartments_projection_from_source(self) -> None:
        """Bootstrap/rebuild the projection from the shared database."""
        with self._connection:
            self._connection.execute(
                "DELETE FROM apartments_projection "
                "WHERE id NOT IN (SELECT id FROM apartments)"
            )
            self._connection.execute(
                """
                INSERT INTO apartments_projection
                    (id, name, address, active, revision)
                SELECT id, name, address, active, revision
                FROM apartments
                WHERE true
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    address = excluded.address,
                    active = excluded.active,
                    revision = excluded.revision
                WHERE excluded.revision > apartments_projection.revision
                """
            )

    # ------------------------------------------------------------------
    # Bookings source table
    # ------------------------------------------------------------------
    def _fetch_booking_source_row(self, booking_id: int) -> sqlite3.Row | None:
        return self._connection.execute(
            f"SELECT {_BOOKING_COLUMNS} FROM bookings WHERE id = ?",
            (booking_id,),
        ).fetchone()

    @staticmethod
    def _booking_payload(row: sqlite3.Row) -> dict[str, object]:
        return {
            "id": row["id"],
            "apartment_id": row["apartment_id"],
            "start_date": row["start_date"],
            "end_date": row["end_date"],
            "status": row["status"],
            "revision": row["revision"],
        }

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
            booking_id = int(cursor.lastrowid)
            row = self._fetch_booking_source_row(booking_id)
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="booking.created",
                aggregate_id=booking_id,
                revision=int(row["revision"]),
                payload=self._booking_payload(row),
            )
        booking = self.get_booking(booking_id)
        assert booking is not None
        return booking

    def update_booking_dates(
        self, booking_id: int, date_range: DateRange
    ) -> Booking | None:
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE bookings
                SET start_date = ?, end_date = ?, revision = revision + 1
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
            row = self._fetch_booking_source_row(booking_id)
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="booking.updated",
                aggregate_id=booking_id,
                revision=int(row["revision"]),
                payload=self._booking_payload(row),
            )
        return self.get_booking(booking_id)

    def cancel_booking(self, booking_id: int) -> Booking | None:
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE bookings
                SET status = ?, revision = revision + 1
                WHERE id = ? AND status = ?
                """,
                (
                    BookingStatus.CANCELLED.value,
                    booking_id,
                    BookingStatus.ACTIVE.value,
                ),
            )
            if cursor.rowcount == 0:
                return None
            row = self._fetch_booking_source_row(booking_id)
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="booking.cancelled",
                aggregate_id=booking_id,
                revision=int(row["revision"]),
                payload=self._booking_payload(row),
            )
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

    # ------------------------------------------------------------------
    # Outbox
    # ------------------------------------------------------------------
    def list_pending_outbox(self, limit: int = 100) -> list[Event]:
        rows = self._connection.execute(
            """
            SELECT event_id, event_type, aggregate_id, revision,
                   occurred_at, payload
            FROM bookings_outbox
            WHERE published_at IS NULL
            ORDER BY id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            Event(
                event_id=row["event_id"],
                event_type=row["event_type"],
                aggregate_id=row["aggregate_id"],
                revision=row["revision"],
                occurred_at=row["occurred_at"],
                payload=json.loads(row["payload"]),
            )
            for row in rows
        ]

    def mark_outbox_published(self, event_id: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE bookings_outbox SET published_at = ? "
                "WHERE event_id = ? AND published_at IS NULL",
                (utc_now(), event_id),
            )

    def count_unpublished_outbox(self) -> int:
        row = self._connection.execute(
            "SELECT COUNT(*) AS count FROM bookings_outbox "
            "WHERE published_at IS NULL"
        ).fetchone()
        return int(row["count"])
