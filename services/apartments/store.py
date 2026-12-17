"""Persistence owned by the apartments service."""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from common.database import connect
from common.domain import Apartment, BookingStatus, DateRange
from common.events import (
    BOOKING_EVENT_TYPES,
    Event,
    utc_now,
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
        INSERT INTO apartments_outbox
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


def _apartment(row: sqlite3.Row) -> Apartment:
    return Apartment(
        id=row["id"],
        name=row["name"],
        address=row["address"],
        active=bool(row["active"]),
    )


class ApartmentsStore:
    """Apartments source of truth, outbox, and bookings read projection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._connection = connect(self.db_path)

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> ApartmentsStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Apartments source table
    # ------------------------------------------------------------------
    def _fetch_apartment_row(
        self,
        apartment_id: int,
        *,
        include_inactive: bool = False,
    ) -> sqlite3.Row | None:
        query = (
            "SELECT id, name, address, active, revision "
            "FROM apartments WHERE id = ?"
        )
        if not include_inactive:
            query += " AND active = 1"
        return self._connection.execute(query, (apartment_id,)).fetchone()

    @staticmethod
    def _apartment_payload(row: sqlite3.Row) -> dict[str, object]:
        return {
            "id": row["id"],
            "name": row["name"],
            "address": row["address"],
            "active": bool(row["active"]),
            "revision": row["revision"],
        }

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
        row = self._fetch_apartment_row(
            apartment_id, include_inactive=include_inactive
        )
        return _apartment(row) if row is not None else None

    def add_apartment(self, name: str, address: str) -> Apartment:
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO apartments (name, address) VALUES (?, ?)",
                (name, address),
            )
            apartment_id = int(cursor.lastrowid)
            row = self._fetch_apartment_row(apartment_id)
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="apartment.created",
                aggregate_id=apartment_id,
                revision=int(row["revision"]),
                payload=self._apartment_payload(row),
            )
        return _apartment(row)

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

        fields.append("revision = revision + 1")
        values.append(apartment_id)
        with self._connection:
            cursor = self._connection.execute(
                f"UPDATE apartments SET {', '.join(fields)} "
                "WHERE id = ? AND active = 1",
                values,
            )
            if cursor.rowcount == 0:
                return None
            row = self._fetch_apartment_row(apartment_id)
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="apartment.updated",
                aggregate_id=apartment_id,
                revision=int(row["revision"]),
                payload=self._apartment_payload(row),
            )
        return _apartment(row)

    def remove_apartment(self, apartment_id: int) -> bool:
        """Soft-delete an apartment so its booking history stays readable."""
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE apartments "
                "SET active = 0, revision = revision + 1 "
                "WHERE id = ? AND active = 1",
                (apartment_id,),
            )
            if cursor.rowcount == 0:
                return False
            row = self._fetch_apartment_row(
                apartment_id, include_inactive=True
            )
            assert row is not None
            _append_outbox(
                self._connection,
                event_type="apartment.deleted",
                aggregate_id=apartment_id,
                revision=int(row["revision"]),
                payload=self._apartment_payload(row),
            )
        return True

    # ------------------------------------------------------------------
    # Bookings projection (kept current through booking events)
    # ------------------------------------------------------------------
    def has_active_bookings(self, apartment_id: int) -> bool:
        row = self._connection.execute(
            """
            SELECT 1
            FROM bookings_projection
            WHERE apartment_id = ? AND status = ?
            LIMIT 1
            """,
            (apartment_id, BookingStatus.ACTIVE.value),
        ).fetchone()
        return row is not None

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
                  FROM bookings_projection AS b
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

    def apply_booking_event(self, event: Event) -> bool:
        """Apply one booking event idempotently and in revision order."""
        if event.event_type not in BOOKING_EVENT_TYPES:
            return False
        payload = event.payload
        with self._connection:
            inserted = self._connection.execute(
                """
                INSERT OR IGNORE INTO apartments_processed_events
                    (event_id, processed_at)
                VALUES (?, ?)
                """,
                (event.event_id, utc_now()),
            )
            if inserted.rowcount == 0:
                return False
            self._connection.execute(
                """
                INSERT INTO bookings_projection
                    (id, apartment_id, start_date, end_date, status, revision)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    apartment_id = excluded.apartment_id,
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    status = excluded.status,
                    revision = excluded.revision
                WHERE excluded.revision > bookings_projection.revision
                """,
                (
                    int(payload["id"]),
                    int(payload["apartment_id"]),
                    str(payload["start_date"]),
                    str(payload["end_date"]),
                    str(payload["status"]),
                    int(payload["revision"]),
                ),
            )
        return True

    def sync_bookings_projection_from_source(self) -> None:
        """Bootstrap/rebuild the projection from the shared database."""
        with self._connection:
            self._connection.execute(
                "DELETE FROM bookings_projection "
                "WHERE id NOT IN (SELECT id FROM bookings)"
            )
            self._connection.execute(
                """
                INSERT INTO bookings_projection
                    (id, apartment_id, start_date, end_date, status, revision)
                SELECT id, apartment_id, start_date, end_date, status, revision
                FROM bookings
                WHERE true
                ON CONFLICT(id) DO UPDATE SET
                    apartment_id = excluded.apartment_id,
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    status = excluded.status,
                    revision = excluded.revision
                WHERE excluded.revision > bookings_projection.revision
                """
            )

    # ------------------------------------------------------------------
    # Outbox
    # ------------------------------------------------------------------
    def list_pending_outbox(self, limit: int = 100) -> list[Event]:
        rows = self._connection.execute(
            """
            SELECT event_id, event_type, aggregate_id, revision,
                   occurred_at, payload
            FROM apartments_outbox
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
                "UPDATE apartments_outbox SET published_at = ? "
                "WHERE event_id = ? AND published_at IS NULL",
                (utc_now(), event_id),
            )

    def count_unpublished_outbox(self) -> int:
        row = self._connection.execute(
            "SELECT COUNT(*) AS count FROM apartments_outbox "
            "WHERE published_at IS NULL"
        ).fetchone()
        return int(row["count"])
