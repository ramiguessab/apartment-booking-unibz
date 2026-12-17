"""RabbitMQ publisher and consumer adapters for integration events."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import pika

from .events import Event

logger = logging.getLogger(__name__)

EXCHANGE = "apartment-booking.events"
DEAD_LETTER_EXCHANGE = "apartment-booking.dlx"


@dataclass(frozen=True, slots=True)
class RabbitSettings:
    url: str
    exchange: str = EXCHANGE
    dead_letter_exchange: str = DEAD_LETTER_EXCHANGE

    @classmethod
    def from_env(cls) -> RabbitSettings:
        return cls(
            url=os.environ.get(
                "APARTMENT_BOOKING_AMQP_URL",
                "amqp://booking:booking@localhost:5672/%2F",
            )
        )

    def connection_parameters(self) -> pika.ConnectionParameters:
        parsed = urlparse(self.url)
        virtual_host = unquote(parsed.path[1:]) if parsed.path else "/"
        if not virtual_host:
            virtual_host = "/"
        credentials = pika.PlainCredentials(
            unquote(parsed.username or "guest"),
            unquote(parsed.password or "guest"),
        )
        return pika.ConnectionParameters(
            host=parsed.hostname or "localhost",
            port=parsed.port or 5672,
            virtual_host=virtual_host,
            credentials=credentials,
            socket_timeout=5,
            blocked_connection_timeout=5,
            heartbeat=30,
        )


class RabbitPublisher:
    """Durable publisher using publisher confirms and reconnects on demand."""

    def __init__(self, settings: RabbitSettings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._connection: pika.BlockingConnection | None = None
        self._channel: pika.adapters.blocking_connection.BlockingChannel | None = (
            None
        )

    def _ensure_channel(
        self,
    ) -> pika.adapters.blocking_connection.BlockingChannel:
        if (
            self._connection is not None
            and self._connection.is_open
            and self._channel is not None
        ):
            return self._channel
        self._close()
        connection = pika.BlockingConnection(self.settings.connection_parameters())
        channel = connection.channel()
        channel.exchange_declare(
            exchange=self.settings.exchange,
            exchange_type="topic",
            durable=True,
        )
        channel.confirm_delivery()
        self._connection = connection
        self._channel = channel
        return channel

    def _close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.close()
            except Exception:
                pass
        self._connection = None
        self._channel = None

    def publish(self, event: Event) -> None:
        body = event.to_json().encode("utf-8")
        with self._lock:
            try:
                channel = self._ensure_channel()
                channel.basic_publish(
                    exchange=self.settings.exchange,
                    routing_key=event.event_type,
                    body=body,
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                        message_id=event.event_id,
                        type=event.event_type,
                    ),
                    mandatory=True,
                )
            except Exception:
                self._close()
                raise

    def close(self) -> None:
        with self._lock:
            self._close()


MessageHandler = Callable[[Event], bool]


class RabbitConsumer:
    """Consumes one durable queue on a background thread with automatic retry."""

    def __init__(
        self,
        settings: RabbitSettings,
        queue_name: str,
        routing_keys: tuple[str, ...],
        handler: MessageHandler,
        *,
        on_connected: Callable[[], None] | None = None,
        consumer_logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.queue_name = queue_name
        self.routing_keys = routing_keys
        self.handler = handler
        self.on_connected = on_connected
        self._logger = consumer_logger or logger
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def dead_letter_queue(self) -> str:
        return f"{self.queue_name}.dlq"

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name=f"consumer-{self.queue_name}", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._thread = None

    def _declare(self, channel) -> None:
        self._logger.debug("Declaring queue %s", self.queue_name)
        channel.exchange_declare(
            exchange=self.settings.exchange,
            exchange_type="topic",
            durable=True,
        )
        channel.exchange_declare(
            exchange=self.settings.dead_letter_exchange,
            exchange_type="direct",
            durable=True,
        )
        channel.queue_declare(queue=self.dead_letter_queue, durable=True)
        channel.queue_bind(
            queue=self.dead_letter_queue,
            exchange=self.settings.dead_letter_exchange,
            routing_key=self.queue_name,
        )
        channel.queue_declare(
            queue=self.queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": self.settings.dead_letter_exchange,
                "x-dead-letter-routing-key": self.queue_name,
            },
        )
        for routing_key in self.routing_keys:
            channel.queue_bind(
                queue=self.queue_name,
                exchange=self.settings.exchange,
                routing_key=routing_key,
            )

    def _deliver(self, channel, method, body: bytes) -> None:
        try:
            event = Event.from_json(body.decode("utf-8"))
            self.handler(event)
        except Exception:
            self._logger.exception(
                "Rejecting message from %s to dead-letter queue",
                self.queue_name,
            )
            channel.basic_nack(
                delivery_tag=method.delivery_tag, requeue=False
            )
        else:
            channel.basic_ack(delivery_tag=method.delivery_tag)

    def _run(self) -> None:
        while not self._stop.is_set():
            connection = None
            try:
                connection = pika.BlockingConnection(
                    self.settings.connection_parameters()
                )
                channel = connection.channel()
                self._declare(channel)
                if self.on_connected is not None:
                    self.on_connected()
                channel.basic_qos(prefetch_count=10)
                messages = channel.consume(
                    self.queue_name,
                    auto_ack=False,
                    inactivity_timeout=0.5,
                )
                try:
                    for method, _properties, body in messages:
                        if self._stop.is_set():
                            break
                        if method is None:
                            continue
                        self._deliver(channel, method, body)
                finally:
                    if connection.is_open:
                        channel.cancel()
            except Exception:
                if self._stop.is_set():
                    break
                self._logger.exception(
                    "RabbitMQ consumer %s disconnected; retrying",
                    self.queue_name,
                )
                self._stop.wait(1.0)
            finally:
                if connection is not None and connection.is_open:
                    try:
                        connection.close()
                    except Exception:
                        pass
