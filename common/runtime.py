"""Per-service event runtime wiring outbox relays and projection consumers."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .events import (
    Event,
    EventPublisher,
    LocalEventPublisher,
    OutboxRelay,
    OutboxRelayWorker,
)
from .rabbit import RabbitConsumer, RabbitPublisher, RabbitSettings


class EventRuntime:
    """Connects one service to the queue and keeps its projection updated."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        store_factory: Callable[[str | Path], Any],
        apply_method: str,
        sync_method: str,
        queue_name: str,
        routing_keys: tuple[str, ...],
        bus: EventPublisher | None = None,
    ) -> None:
        self.db_path = db_path
        self.store_factory = store_factory
        self.apply_method = apply_method
        self.sync_method = sync_method
        self.queue_name = queue_name
        self.routing_keys = routing_keys
        self.bus = bus
        self._consume_lock = threading.Lock()
        self.consumer_store: Any = None
        self.relay_store: Any = None
        self.relay: OutboxRelay | None = None
        self.publisher: EventPublisher | None = None
        self.worker: OutboxRelayWorker | None = None
        self.consumer: RabbitConsumer | None = None

    def start(self) -> None:
        self.consumer_store = self.store_factory(self.db_path)
        self._sync_projection()
        self.relay_store = self.store_factory(self.db_path)

        if self.bus is not None:
            self.publisher = self.bus
            self.relay = OutboxRelay(self.relay_store, self.bus)
            self.bus.subscribe(self._handle_event)  # type: ignore[attr-defined]
            return

        settings = RabbitSettings.from_env()
        publisher = RabbitPublisher(settings)
        self.publisher = publisher
        self.relay = OutboxRelay(self.relay_store, publisher)
        self.worker = OutboxRelayWorker(self.relay)
        self.consumer = RabbitConsumer(
            settings,
            self.queue_name,
            self.routing_keys,
            self._handle_event,
            on_connected=self._sync_projection,
        )
        self.worker.start()
        self.consumer.start()

    def stop(self) -> None:
        if self.bus is not None:
            self.bus.unsubscribe(self._handle_event)  # type: ignore[attr-defined]
        if self.consumer is not None:
            self.consumer.stop()
        if self.worker is not None:
            self.worker.stop()
        if isinstance(self.publisher, RabbitPublisher):
            self.publisher.close()
        if self.relay_store is not None:
            self.relay_store.close()
        if self.consumer_store is not None:
            self.consumer_store.close()

    def on_change(self) -> None:
        # Local CLI/tests need immediate in-process propagation. In the
        # deployed stack the background relay worker publishes pending outbox
        # rows so API writes never block on broker availability.
        if self.relay is not None and self.bus is not None:
            self.relay.publish_pending_safe()

    def _handle_event(self, event: Event) -> None:
        with self._consume_lock:
            getattr(self.consumer_store, self.apply_method)(event)

    def _sync_projection(self) -> None:
        with self._consume_lock:
            getattr(self.consumer_store, self.sync_method)()
