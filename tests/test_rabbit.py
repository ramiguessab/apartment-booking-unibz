from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from common import rabbit as rabbit_module
from common.events import Event
from common.rabbit import (
    RabbitConsumer,
    RabbitPublisher,
    RabbitSettings,
)


def _event(event_type: str = "apartment.created") -> Event:
    return Event(
        event_id="id-1",
        event_type=event_type,
        aggregate_id=1,
        revision=1,
        occurred_at="2026-01-01T00:00:00+00:00",
        payload={"id": 1},
    )


def test_rabbit_settings_parse_env_and_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "APARTMENT_BOOKING_AMQP_URL",
        "amqp://user%20x:p%40ss@rabbit.local:5673/%2F",
    )
    settings = RabbitSettings.from_env()
    assert settings.url.startswith("amqp://")
    params = settings.connection_parameters()
    assert params.host == "rabbit.local"
    assert params.port == 5673
    assert params.virtual_host == "/"
    assert params.credentials.username == "user x"
    assert params.credentials.password == "p@ss"

    minimal = RabbitSettings("amqp://localhost")
    minimal_params = minimal.connection_parameters()
    assert minimal_params.host == "localhost"
    assert minimal_params.port == 5672
    assert minimal_params.virtual_host == "/"
    assert minimal_params.credentials.username == "guest"
    assert minimal_params.credentials.password == "guest"


class FakePublishChannel:
    def __init__(self, connection) -> None:
        self.connection = connection
        self.exchange_declares: list[dict] = []
        self.confirmed = False
        self.published: list[dict] = []
        self.fail = False

    def exchange_declare(self, **kwargs) -> None:
        self.exchange_declares.append(kwargs)

    def confirm_delivery(self) -> None:
        self.confirmed = True

    def basic_publish(self, **kwargs) -> None:
        if self.fail:
            raise RuntimeError("publish failed")
        self.published.append(kwargs)


def test_rabbit_publisher_publishes_reuses_and_reconnects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connections: list[SimpleNamespace] = []

    def make_connection(params) -> SimpleNamespace:
        channel = FakePublishChannel(None)
        connection = SimpleNamespace(
            channel_obj=channel,
            is_open=True,
            closed=0,
            close_fail=False,
        )
        channel.connection = connection

        def channel_method() -> FakePublishChannel:
            return channel

        def close() -> None:
            connection.closed += 1
            if connection.close_fail:
                raise RuntimeError("close failed")
            connection.is_open = False

        connection.channel = channel_method
        connection.close = close
        connections.append(connection)
        return connection

    monkeypatch.setattr(
        rabbit_module.pika, "BlockingConnection", make_connection
    )
    monkeypatch.setattr(
        rabbit_module.pika,
        "BasicProperties",
        lambda **kwargs: SimpleNamespace(**kwargs),
    )

    publisher = RabbitPublisher(RabbitSettings("amqp://localhost"))
    event = _event()
    publisher.publish(event)
    publisher.publish(event)
    assert len(connections) == 1
    channel = connections[0].channel_obj
    assert channel.confirmed
    assert channel.exchange_declares[0]["exchange"] == rabbit_module.EXCHANGE
    assert channel.exchange_declares[0]["durable"] is True
    assert len(channel.published) == 2
    assert channel.published[0]["routing_key"] == "apartment.created"
    assert channel.published[0]["mandatory"] is True
    assert channel.published[0]["properties"].delivery_mode == 2
    assert channel.published[0]["properties"].message_id == "id-1"

    channel.fail = True
    with pytest.raises(RuntimeError, match="publish failed"):
        publisher.publish(event)
    assert connections[0].closed == 1
    channel.fail = False
    publisher.publish(event)
    assert len(connections) == 2

    connections[1].close_fail = True
    publisher.close()
    assert connections[1].closed == 1
    publisher.publish(event)
    assert len(connections) == 3
    publisher.close()
    assert connections[2].closed == 1
    publisher.close()


class FakeMessageChannel:
    def __init__(self, messages) -> None:
        self.messages = messages
        self.declares: list[tuple[str, dict]] = []
        self.binds: list[dict] = []
        self.acks: list[int] = []
        self.nacks: list[tuple[int, bool]] = []
        self.qos: list[int] = []
        self.cancelled = 0

    def exchange_declare(self, **kwargs) -> None:
        self.declares.append(("exchange", kwargs))

    def queue_declare(self, **kwargs) -> None:
        self.declares.append(("queue", kwargs))

    def queue_bind(self, **kwargs) -> None:
        self.binds.append(kwargs)

    def basic_qos(self, **kwargs) -> None:
        self.qos.append(kwargs["prefetch_count"])

    def consume(self, queue, auto_ack, inactivity_timeout):
        return self.messages

    def basic_ack(self, delivery_tag) -> None:
        self.acks.append(delivery_tag)

    def basic_nack(self, delivery_tag, requeue) -> None:
        self.nacks.append((delivery_tag, requeue))

    def cancel(self) -> None:
        self.cancelled += 1


class FakeConsumerConnection:
    def __init__(self, channel, close_fail=False) -> None:
        self.channel_obj = channel
        self.is_open = True
        self.close_fail = close_fail
        self.closed = 0

    def channel(self):
        return self.channel_obj

    def close(self) -> None:
        self.closed += 1
        if self.close_fail:
            raise RuntimeError("close failed")
        self.is_open = False


def test_rabbit_consumer_declares_queues_and_handles_deliveries() -> None:
    channel = FakeMessageChannel([])
    consumer = RabbitConsumer(
        RabbitSettings("amqp://localhost"),
        "bookings.apartments",
        ("apartment.created", "apartment.updated"),
        lambda event: True,
    )
    assert consumer.dead_letter_queue == "bookings.apartments.dlq"
    consumer._declare(channel)
    exchanges = [
        call[1] for call in channel.declares if call[0] == "exchange"
    ]
    assert [exchange["exchange"] for exchange in exchanges] == [
        rabbit_module.EXCHANGE,
        rabbit_module.DEAD_LETTER_EXCHANGE,
    ]
    queues = [call[1] for call in channel.declares if call[0] == "queue"]
    assert queues[0]["queue"] == "bookings.apartments.dlq"
    assert queues[1]["queue"] == "bookings.apartments"
    assert queues[1]["arguments"]["x-dead-letter-exchange"] == (
        rabbit_module.DEAD_LETTER_EXCHANGE
    )
    assert len(channel.binds) == 3

    received: list[Event] = []

    def handler(event: Event) -> bool:
        if event.event_type == "apartment.created":
            received.append(event)
        return True

    consumer.handler = handler
    consumer._deliver(
        channel,
        SimpleNamespace(delivery_tag=1),
        _event().to_json().encode("utf-8"),
    )
    assert len(received) == 1
    assert channel.acks == [1]

    consumer._deliver(
        channel, SimpleNamespace(delivery_tag=2), b"not-json"
    )
    assert channel.nacks == [(2, False)]

    def broken_handler(event: Event) -> bool:
        raise RuntimeError("handler failed")

    consumer.handler = broken_handler
    consumer._deliver(
        channel,
        SimpleNamespace(delivery_tag=3),
        _event().to_json().encode("utf-8"),
    )
    assert channel.nacks[-1] == (3, False)


def test_rabbit_consumer_run_loop_starts_consumes_and_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good_body = _event().to_json().encode("utf-8")
    bad_body = b"broken"
    consumed: list[Event] = []

    def messages():
        yield (None, None, None)
        yield (SimpleNamespace(delivery_tag=1), None, good_body)
        yield (SimpleNamespace(delivery_tag=2), None, bad_body)
        while True:
            time.sleep(0.01)
            yield (None, None, None)

    channel = FakeMessageChannel(messages())
    connection = FakeConsumerConnection(channel, close_fail=True)
    created: list[FakeConsumerConnection] = []

    def make_connection(params):
        created.append(connection)
        return connection

    monkeypatch.setattr(
        rabbit_module.pika, "BlockingConnection", make_connection
    )
    connected = 0

    def on_connected() -> None:
        nonlocal connected
        connected += 1

    def handler(event: Event) -> bool:
        consumed.append(event)
        return True

    consumer = RabbitConsumer(
        RabbitSettings("amqp://localhost"),
        "test.queue",
        ("apartment.created",),
        handler,
        on_connected=on_connected,
    )
    consumer.start()
    consumer.start()
    deadline = time.monotonic() + 2.0
    while len(channel.nacks) < 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    consumer.stop()
    consumer.stop()
    assert connected == 1
    assert len(consumed) == 1
    assert channel.acks == [1]
    assert channel.nacks == [(2, False)]
    assert channel.cancelled >= 1
    assert connection.closed == 1
    assert len(created) == 1


def test_rabbit_consumer_retries_after_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel = FakeMessageChannel([])

    def failing_consume(*args, **kwargs):
        raise RuntimeError("disconnected")

    channel.consume = failing_consume  # type: ignore[method-assign]
    connection = FakeConsumerConnection(channel)
    monkeypatch.setattr(
        rabbit_module.pika,
        "BlockingConnection",
        lambda params: connection,
    )
    consumer = RabbitConsumer(
        RabbitSettings("amqp://localhost"),
        "retry.queue",
        ("booking.created",),
        lambda event: True,
    )
    consumer.start()
    time.sleep(0.1)
    consumer.stop()
    assert connection.closed == 1
