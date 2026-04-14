from __future__ import annotations

from types import SimpleNamespace

from pika.spec import BasicProperties

from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient, TransientWorkerError


class FakeChannel:
    def __init__(self, messages=None) -> None:
        self.messages = list(messages or [])
        self.exchange_declarations = []
        self.queue_declarations = []
        self.queue_bindings = []
        self.published = []
        self.acks = []

    def exchange_declare(self, **kwargs):
        self.exchange_declarations.append(kwargs)

    def queue_declare(self, **kwargs):
        self.queue_declarations.append(kwargs)
        return SimpleNamespace(method=SimpleNamespace(message_count=len(self.messages)))

    def queue_bind(self, **kwargs):
        self.queue_bindings.append(kwargs)

    def basic_publish(self, **kwargs):
        self.published.append(kwargs)

    def basic_get(self, queue, auto_ack):
        if not self.messages:
            return None, None, None
        return self.messages.pop(0)

    def basic_ack(self, delivery_tag):
        self.acks.append(delivery_tag)


class FakeContext:
    def __init__(self, channel: FakeChannel) -> None:
        self.channel = channel

    def __enter__(self):
        return self.channel

    def __exit__(self, exc_type, exc, tb):
        return False


def build_client() -> RabbitMQClient:
    return RabbitMQClient(
        url="amqp://guest:guest@localhost:5672/%2F",
        exchange="auction.items",
        dlx_exchange="auction.items.dlx",
        discovered_queue="auction.items.discovered",
        discovered_dlq="auction.items.discovered.dlq",
        route_queue="auction.items.route",
        route_dlq="auction.items.route.dlq",
        update_queue="auction.items.update",
        update_dlq="auction.items.update.dlq",
        insert_queue="auction.items.insert",
        insert_dlq="auction.items.insert.dlq",
        persist_queue="auction.items.persist",
        persist_dlq="auction.items.persist.dlq",
        classify_queue="auction.items.classify",
        classify_dlq="auction.items.classify.dlq",
        max_retries=1,
    )


def test_declare_topology_creates_main_queues_and_dlqs() -> None:
    client = build_client()
    channel = FakeChannel()

    client.declare_topology(channel)  # type: ignore[arg-type]

    declared_names = [item["queue"] for item in channel.queue_declarations]
    assert "auction.items.discovered" in declared_names
    assert "auction.items.discovered.dlq" in declared_names
    assert "auction.items.route" in declared_names
    assert "auction.items.update" in declared_names
    assert "auction.items.insert" in declared_names
    assert "auction.items.persist" in declared_names
    assert "auction.items.classify.dlq" in declared_names


def test_publish_serializes_json_payload(monkeypatch) -> None:
    client = build_client()
    channel = FakeChannel()
    monkeypatch.setattr(client, "channel", lambda: FakeContext(channel))

    client.publish("auction.items.discovered", {"item_id": "1"})

    published = channel.published[0]
    assert published["routing_key"] == "auction.items.discovered"
    assert published["body"] == b'{"item_id": "1"}'


def test_consume_requeues_transient_failure_then_dlqs(monkeypatch) -> None:
    client = build_client()
    props = BasicProperties(headers={"x-retry-count": 1})
    channel = FakeChannel(
        messages=[(SimpleNamespace(delivery_tag=1), props, b'{"item_id":"1"}')]
    )
    monkeypatch.setattr(client, "channel", lambda: FakeContext(channel))

    def handler(_: bytes) -> None:
        raise TransientWorkerError("retry me")

    processed = client.consume("auction.items.discovered", handler, limit=1)

    assert processed == 1
    assert channel.acks == [1]
    assert channel.published[0]["exchange"] == "auction.items.dlx"
    assert channel.published[0]["routing_key"] == "auction.items.discovered.dlq"
    assert b'"error_code": "transient_worker_error"' in channel.published[0]["body"]


def test_consume_dlqs_fatal_failures(monkeypatch) -> None:
    client = build_client()
    channel = FakeChannel(
        messages=[(SimpleNamespace(delivery_tag=2), BasicProperties(headers={}), b'{}')]
    )
    monkeypatch.setattr(client, "channel", lambda: FakeContext(channel))

    def handler(_: bytes) -> None:
        raise FatalWorkerError("bad payload")

    processed = client.consume("auction.items.persist", handler, limit=1)

    assert processed == 1
    assert channel.acks == [2]
    assert channel.published[0]["routing_key"] == "auction.items.persist.dlq"
    assert b'"error_code": "fatal_worker_error"' in channel.published[0]["body"]


def test_requeue_dlq_republishes_original_payload(monkeypatch) -> None:
    client = build_client()
    dlq_body = (
        b'{"source_queue":"auction.items.classify","failed_at":"2026-04-05T00:00:00+00:00",'
        b'"error_code":"classifier_execution_failed","error_message":"boom","error_context":{},'
        b'"retry_count":1,"payload":{"item_db_id":123}}'
    )
    channel = FakeChannel(messages=[(SimpleNamespace(delivery_tag=3), BasicProperties(headers={}), dlq_body)])
    monkeypatch.setattr(client, "channel", lambda: FakeContext(channel))

    processed = client.requeue_dlq("auction.items.classify", limit=1)

    assert processed == 1
    assert channel.acks == [3]
    assert channel.published[0]["routing_key"] == "auction.items.classify"
    assert channel.published[0]["body"] == b'{"item_db_id": 123}'
