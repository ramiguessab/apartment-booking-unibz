from __future__ import annotations

import sqlite3
import time
from datetime import date
from pathlib import Path
import pytest

from common import openapi as openapi_module
from common import runtime as runtime_module
from services.apartments.service import ApartmentsService
from services.apartments.store import ApartmentsStore
from services.bookings.service import BookingsService
from services.bookings.store import BookingsStore
from common.database import connect
from common.errors import ConflictError
from common.events import (
    Event,
    LocalEventPublisher,
    OutboxRelay,
    OutboxRelayWorker,
)


def _payload(
    *,
    name: str = "Sunny Loft",
    revision: int = 1,
    active: bool = True,
) -> dict[str, object]:
    return {
        "id": 1,
        "name": name,
        "address": "Via Roma 1",
        "active": active,
        "revision": revision,
    }


class FlakyPublisher:
    def __init__(self) -> None:
        self.fail = True
        self.published: list[Event] = []

    def publish(self, event: Event) -> None:
        if self.fail:
            raise RuntimeError("broker unavailable")
        self.published.append(event)


def test_event_json_round_trip() -> None:
    event = Event(
        event_id="abc",
        event_type="apartment.created",
        aggregate_id=1,
        revision=1,
        occurred_at="2026-01-01T00:00:00+00:00",
        payload={"id": 1},
    )
    assert Event.from_json(event.to_json()) == event


def test_outbox_retries_failed_publications_and_worker_drains(
    tmp_path: Path,
) -> None:
    store = ApartmentsStore(tmp_path / "outbox.db")
    service = ApartmentsService(store)
    service.add_apartment("Sunny Loft", "Via Roma 1")
    assert store.count_unpublished_outbox() == 1

    publisher = FlakyPublisher()
    relay = OutboxRelay(store, publisher)
    with pytest.raises(RuntimeError):
        relay.publish_pending()
    assert store.count_unpublished_outbox() == 1
    assert relay.publish_pending_safe() == 0

    publisher.fail = False
    assert relay.publish_pending_safe() == 1
    assert store.count_unpublished_outbox() == 0
    assert len(publisher.published) == 1
    assert publisher.published[0].event_type == "apartment.created"

    service.add_apartment("Mountain View", "Via Dolomiti 7")
    worker = OutboxRelayWorker(relay, interval=0.01)
    worker.start()
    worker.start()
    deadline = time.monotonic() + 1.0
    while store.count_unpublished_outbox() and time.monotonic() < deadline:
        time.sleep(0.01)
    worker.stop()
    worker.stop()
    assert store.count_unpublished_outbox() == 0
    assert len(publisher.published) == 2
    store.close()


def test_projection_updates_are_idempotent_and_ordered(tmp_path: Path) -> None:
    database = tmp_path / "projection.db"
    with ApartmentsStore(database) as apartments, BookingsStore(
        database
    ) as bookings:
        wrong_apartment = Event("x1", "apartment.created", 1, 1, "now", {})
        wrong_booking = Event("x2", "booking.created", 1, 1, "now", {})
        assert not apartments.apply_booking_event(wrong_apartment)
        assert not bookings.apply_apartment_event(wrong_booking)

        newer = Event(
            "e1",
            "apartment.updated",
            1,
            2,
            "now",
            _payload(name="Sunny Studio", revision=2),
        )
        duplicate = Event(
            "e1",
            "apartment.updated",
            1,
            2,
            "now",
            _payload(name="Sunny Studio", revision=2),
        )
        older = Event(
            "e2",
            "apartment.updated",
            1,
            1,
            "now",
            _payload(name="Stale Name", revision=1),
        )
        assert bookings.apply_apartment_event(newer)
        assert not bookings.apply_apartment_event(duplicate)
        assert bookings.apply_apartment_event(older)
        projected = bookings.get_apartment(1, include_inactive=True)
        assert projected is not None
        assert projected.name == "Sunny Studio"

        booking_event = Event(
            "b1",
            "booking.created",
            1,
            2,
            "now",
            {
                "id": 1,
                "apartment_id": 1,
                "start_date": "2026-07-01",
                "end_date": "2026-07-10",
                "status": "active",
                "revision": 2,
            },
        )
        assert apartments.apply_booking_event(booking_event)
        assert not apartments.apply_booking_event(booking_event)
        stale_payload = dict(booking_event.payload)
        stale_payload["revision"] = 1
        stale_payload["end_date"] = "2026-07-20"
        assert apartments.apply_booking_event(
            Event("b2", "booking.updated", 1, 1, "now", stale_payload)
        )
        assert apartments.has_active_bookings(1)


def test_split_services_communicate_only_through_bus_events(
    tmp_path: Path,
) -> None:
    database = tmp_path / "split.db"
    apartment_store = ApartmentsStore(database)
    booking_store = BookingsStore(database)
    bus = LocalEventPublisher()
    bus.subscribe(booking_store.apply_apartment_event)
    bus.subscribe(apartment_store.apply_booking_event)
    apartment_relay = OutboxRelay(apartment_store, bus)
    booking_relay = OutboxRelay(booking_store, bus)
    apartments = ApartmentsService(
        apartment_store, on_change=apartment_relay.publish_pending
    )
    bookings = BookingsService(
        booking_store, on_change=booking_relay.publish_pending
    )

    apartment = apartments.add_apartment("Sunny Loft", "Via Roma 1")
    booking = bookings.create_booking(
        apartment.id, date(2026, 7, 1), date(2026, 7, 10)
    )
    assert booking.apartment_name == "Sunny Loft"
    assert apartments.search_apartments(
        date(2026, 7, 1), date(2026, 7, 10)
    ) == []
    with pytest.raises(ConflictError):
        apartments.remove_apartment(apartment.id)

    apartments.update_apartment(apartment.id, name="Sunny Studio")
    assert bookings.get_booking(booking.id).apartment_name == "Sunny Studio"
    assert apartments.search_apartments(
        date(2026, 7, 1), date(2026, 7, 10)
    ) == []

    bookings.cancel_booking(booking.id)
    assert apartments.search_apartments(
        date(2026, 7, 1), date(2026, 7, 10)
    ) == [apartment.__class__(
        id=apartment.id,
        name="Sunny Studio",
        address="Via Roma 1",
    )]
    apartments.remove_apartment(apartment.id)
    assert booking_store.get_apartment(
        apartment.id, include_inactive=True
    ).active is False
    apartment_store.close()
    booking_store.close()


def test_store_branch_helpers_and_outbox_counts(tmp_path: Path) -> None:
    database = tmp_path / "branches.db"
    apartment_store = ApartmentsStore(database)
    booking_store = BookingsStore(database)
    apartment = apartment_store.add_apartment("Sunny Loft", "Via Roma 1")
    assert apartment_store.update_apartment(apartment.id).id == apartment.id
    assert apartment_store.count_unpublished_outbox() == 1
    assert booking_store.count_unpublished_outbox() == 0

    assert apartment_store.remove_apartment(apartment.id)
    assert not apartment_store.remove_apartment(apartment.id)
    assert apartment_store.update_apartment(apartment.id, name="Gone") is None

    # Projection must know about the (inactive) apartment to write bookings.
    booking_store.sync_apartments_projection_from_source()
    apartment_store.sync_bookings_projection_from_source()
    apartment_store.add_apartment("Second", "Via Roma 2")
    apartment_store.close()
    booking_store.close()


def test_bookings_store_rejects_noop_updates(tmp_path: Path) -> None:
    from common.domain import DateRange

    database = tmp_path / "noop.db"
    store = BookingsStore(database)
    apartment_store = ApartmentsStore(database)
    apartment = apartment_store.add_apartment("Sunny Loft", "Via Roma 1")
    store.sync_apartments_projection_from_source()
    assert store.update_booking_dates(
        999, DateRange(date(2026, 7, 1), date(2026, 7, 2))
    ) is None
    assert store.cancel_booking(999) is None
    store.close()
    apartment_store.close()
    assert apartment.id == 1


def test_connect_migrates_existing_database_without_revision(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy.db"
    raw = sqlite3.connect(database)
    raw.executescript(
        """
        CREATE TABLE apartments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            apartment_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        );
        """
    )
    raw.commit()
    raw.close()

    connection = connect(database)
    try:
        for table in ("apartments", "bookings"):
            columns = {
                row["name"]
                for row in connection.execute(f"PRAGMA table_info({table})")
            }
            assert "revision" in columns
    finally:
        connection.close()


def test_runtime_prepares_rabbit_components_and_stops_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, int] = {
        "publisher": 0,
        "publish": 0,
        "worker_start": 0,
        "worker_stop": 0,
        "consumer_start": 0,
        "consumer_stop": 0,
        "close": 0,
    }

    class FakePublisher:
        def __init__(self, settings) -> None:
            calls["publisher"] += 1

        def publish(self, event: Event) -> None:
            calls["publish"] += 1

        def close(self) -> None:
            calls["close"] += 1

    class FakeWorker:
        def __init__(self, relay) -> None:
            self.relay = relay

        def start(self) -> None:
            calls["worker_start"] += 1

        def stop(self) -> None:
            calls["worker_stop"] += 1

    class FakeConsumer:
        def __init__(self, *args, **kwargs) -> None:
            self.on_connected = kwargs.get("on_connected")

        def start(self) -> None:
            calls["consumer_start"] += 1

        def stop(self) -> None:
            calls["consumer_stop"] += 1

    monkeypatch.setattr(runtime_module, "RabbitPublisher", FakePublisher)
    monkeypatch.setattr(runtime_module, "OutboxRelayWorker", FakeWorker)
    monkeypatch.setattr(runtime_module, "RabbitConsumer", FakeConsumer)

    runtime = runtime_module.EventRuntime(
        tmp_path / "runtime.db",
        store_factory=ApartmentsStore,
        apply_method="apply_booking_event",
        sync_method="sync_bookings_projection_from_source",
        queue_name="test.queue",
        routing_keys=("booking.created",),
        bus=None,
    )
    runtime.start()
    assert calls == {
        "publisher": 1,
        "publish": 0,
        "worker_start": 1,
        "worker_stop": 0,
        "consumer_start": 1,
        "consumer_stop": 0,
        "close": 0,
    }
    runtime.relay_store.add_apartment("Sunny Loft", "Via Roma 1")
    runtime.on_change()
    assert calls["publish"] == 0
    runtime.relay.publish_pending_safe()
    assert calls["publish"] == 1
    runtime.stop()
    assert calls["worker_stop"] == 1
    assert calls["consumer_stop"] == 1
    assert calls["close"] == 1


def test_openapi_merge_rejects_conflicts() -> None:
    base = {"paths": {"/a": {}}, "components": {"schemas": {"X": {"a": 1}}}}

    with pytest.raises(ValueError, match="path definitions"):
        openapi_module.merge_openapi(
            base, {"paths": {"/a": {"different": True}}}
        )

    with pytest.raises(ValueError, match="schema"):
        openapi_module.merge_openapi(
            base,
            {
                "paths": {"/b": {}},
                "components": {"schemas": {"X": {"a": 2}}},
            },
        )

    merged = openapi_module.merge_openapi(
        base,
        {
            "paths": {"/a": {}},
            "components": {"schemas": {"X": {"a": 1}, "Y": {"b": 2}}},
        },
    )
    assert set(merged["paths"]) == {"/a"}
    assert merged["components"]["schemas"]["Y"] == {"b": 2}
