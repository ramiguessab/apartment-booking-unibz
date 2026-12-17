"""Event envelope, in-process test transport, and transactional outbox relay."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

logger = logging.getLogger(__name__)

APARTMENT_EVENT_TYPES = frozenset(
    {"apartment.created", "apartment.updated", "apartment.deleted"}
)
BOOKING_EVENT_TYPES = frozenset(
    {"booking.created", "booking.updated", "booking.cancelled"}
)


@dataclass(frozen=True, slots=True)
class Event:
    """A durable integration event exchanged between services."""

    event_id: str
    event_type: str
    aggregate_id: int
    revision: int
    occurred_at: str
    payload: dict[str, Any]

    def to_json(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"), sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> Event:
        data = json.loads(raw)
        return cls(
            event_id=str(data["event_id"]),
            event_type=str(data["event_type"]),
            aggregate_id=int(data["aggregate_id"]),
            revision=int(data["revision"]),
            occurred_at=str(data["occurred_at"]),
            payload=dict(data["payload"]),
        )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventPublisher(Protocol):
    def publish(self, event: Event) -> None: ...


class LocalEventPublisher:
    """Synchronous in-memory publisher used by tests and the local CLI."""

    def __init__(self) -> None:
        self._handlers: list[Callable[[Event], None]] = []
        self.published: list[Event] = []

    def subscribe(self, handler: Callable[[Event], None]) -> None:
        self._handlers.append(handler)

    def unsubscribe(self, handler: Callable[[Event], None]) -> None:
        if handler in self._handlers:
            self._handlers.remove(handler)

    def publish(self, event: Event) -> None:
        self.published.append(event)
        for handler in list(self._handlers):
            handler(event)


class OutboxRelay:
    """Publishes committed, unsent outbox rows through a broker publisher."""

    def __init__(
        self,
        store: Any,
        publisher: EventPublisher,
        *,
        relay_logger: logging.Logger | None = None,
    ) -> None:
        self.store = store
        self.publisher = publisher
        self._lock = threading.Lock()
        self._logger = relay_logger or logger

    def publish_pending(self) -> int:
        with self._lock:
            count = 0
            for event in self.store.list_pending_outbox():
                self.publisher.publish(event)
                self.store.mark_outbox_published(event.event_id)
                count += 1
            return count

    def publish_pending_safe(self) -> int:
        try:
            return self.publish_pending()
        except Exception:  # pragma: no cover - exercised via integration stack
            self._logger.exception("Could not publish pending outbox events")
            return 0


class OutboxRelayWorker:
    """Background polling loop that drains the outbox when the broker is ready."""

    def __init__(
        self,
        relay: OutboxRelay,
        *,
        interval: float = 0.2,
        worker_logger: logging.Logger | None = None,
    ) -> None:
        self.relay = relay
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._logger = worker_logger or logger

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="outbox-relay", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.relay.publish_pending_safe()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._thread = None
