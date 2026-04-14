from __future__ import annotations

import json
from datetime import datetime, timezone
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterator

import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import Basic, BasicProperties
from pydantic import BaseModel

from app.config import get_settings
from app.observability import get_logger


class TransientWorkerError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code or "transient_worker_error"
        self.context = context or {}


class FatalWorkerError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code or "fatal_worker_error"
        self.context = context or {}


@dataclass(frozen=True)
class QueueDefinition:
    name: str
    dlq_name: str


class RabbitMQClient:
    def __init__(
        self,
        *,
        url: str | None = None,
        exchange: str | None = None,
        dlx_exchange: str | None = None,
        discovered_queue: str | None = None,
        discovered_dlq: str | None = None,
        route_queue: str | None = None,
        route_dlq: str | None = None,
        update_queue: str | None = None,
        update_dlq: str | None = None,
        insert_queue: str | None = None,
        insert_dlq: str | None = None,
        persist_queue: str | None = None,
        persist_dlq: str | None = None,
        classify_queue: str | None = None,
        classify_dlq: str | None = None,
        max_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self.url = url or settings.rabbitmq_url
        self.exchange = exchange or settings.rabbitmq_exchange
        self.dlx_exchange = dlx_exchange or settings.rabbitmq_dlx_exchange
        self.max_retries = max_retries if max_retries is not None else settings.rabbitmq_max_retries
        self.logger = get_logger("rabbitmq")
        self.queues = {
            "discovered": QueueDefinition(
                name=discovered_queue or settings.rabbitmq_discovered_queue,
                dlq_name=discovered_dlq or settings.rabbitmq_discovered_dlq,
            ),
            "route": QueueDefinition(
                name=route_queue or settings.rabbitmq_route_queue,
                dlq_name=route_dlq or settings.rabbitmq_route_dlq,
            ),
            "update": QueueDefinition(
                name=update_queue or settings.rabbitmq_update_queue,
                dlq_name=update_dlq or settings.rabbitmq_update_dlq,
            ),
            "insert": QueueDefinition(
                name=insert_queue or settings.rabbitmq_insert_queue,
                dlq_name=insert_dlq or settings.rabbitmq_insert_dlq,
            ),
            "persist": QueueDefinition(
                name=persist_queue or settings.rabbitmq_persist_queue,
                dlq_name=persist_dlq or settings.rabbitmq_persist_dlq,
            ),
            "classify": QueueDefinition(
                name=classify_queue or settings.rabbitmq_classify_queue,
                dlq_name=classify_dlq or settings.rabbitmq_classify_dlq,
            ),
        }

    @contextmanager
    def channel(self) -> Iterator[BlockingChannel]:
        url = self.url or get_settings().require_rabbitmq_url()
        connection = pika.BlockingConnection(pika.URLParameters(url))
        try:
            channel = connection.channel()
            self.declare_topology(channel)
            yield channel
        finally:
            connection.close()

    def declare_topology(self, channel: BlockingChannel) -> None:
        channel.exchange_declare(exchange=self.exchange, exchange_type="direct", durable=True)
        channel.exchange_declare(exchange=self.dlx_exchange, exchange_type="direct", durable=True)
        for definition in self.queues.values():
            channel.queue_declare(
                queue=definition.name,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": self.dlx_exchange,
                    "x-dead-letter-routing-key": definition.dlq_name,
                },
            )
            channel.queue_bind(queue=definition.name, exchange=self.exchange, routing_key=definition.name)
            channel.queue_declare(queue=definition.dlq_name, durable=True)
            channel.queue_bind(
                queue=definition.dlq_name,
                exchange=self.dlx_exchange,
                routing_key=definition.dlq_name,
            )

    def publish(self, queue_name: str, payload: BaseModel | dict[str, Any], *, headers: dict[str, Any] | None = None) -> None:
        body = self._serialize(payload)
        properties = BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            headers=headers or {},
        )
        with self.channel() as channel:
            channel.basic_publish(
                exchange=self.exchange,
                routing_key=queue_name,
                body=body,
                properties=properties,
            )
        self.logger.info("queue_publish", "message published", queue=queue_name, payload_size=len(body))

    def consume(
        self,
        queue_name: str,
        handler: Callable[[bytes], None],
        *,
        limit: int | None = None,
    ) -> int:
        processed = 0
        with self.channel() as channel:
            while limit is None or processed < limit:
                method, properties, body = channel.basic_get(queue=queue_name, auto_ack=False)
                if method is None:
                    break
                headers = dict((properties.headers or {})) if properties else {}
                retry_count = int(headers.get("x-retry-count", 0))
                try:
                    handler(body)
                except TransientWorkerError as exc:
                    self.logger.warning(
                        "queue_consume_transient_error",
                        "transient worker failure",
                        queue=queue_name,
                        retry_count=retry_count,
                        error_code=exc.error_code,
                        error_message=str(exc),
                    )
                    if retry_count < self.max_retries:
                        self._republish(channel, queue_name, body, retry_count + 1)
                    else:
                        self._publish_to_dlq(
                            channel,
                            queue_name,
                            body,
                            error_code=exc.error_code,
                            error_message=str(exc),
                            error_context=exc.context,
                            retry_count=retry_count,
                        )
                    channel.basic_ack(method.delivery_tag)
                except FatalWorkerError as exc:
                    self.logger.error(
                        "queue_consume_fatal_error",
                        "fatal worker failure",
                        queue=queue_name,
                        retry_count=retry_count,
                        error_code=exc.error_code,
                        error_message=str(exc),
                    )
                    self._publish_to_dlq(
                        channel,
                        queue_name,
                        body,
                        error_code=exc.error_code,
                        error_message=str(exc),
                        error_context=exc.context,
                        retry_count=retry_count,
                    )
                    channel.basic_ack(method.delivery_tag)
                else:
                    channel.basic_ack(method.delivery_tag)
                    self.logger.info(
                        "queue_consume_success",
                        "message processed",
                        queue=queue_name,
                        retry_count=retry_count,
                    )
                processed += 1
        return processed

    def get_queue_message_count(self, queue_name: str) -> int:
        with self.channel() as channel:
            result = channel.queue_declare(queue=queue_name, durable=True, passive=True)
            return int(result.method.message_count)

    def purge_queue(self, queue_name: str) -> None:
        with self.channel() as channel:
            channel.queue_purge(queue=queue_name)

    def purge_all(self) -> None:
        with self.channel() as channel:
            for definition in self.queues.values():
                channel.queue_purge(queue=definition.name)
                channel.queue_purge(queue=definition.dlq_name)

    def requeue_dlq(self, queue_name: str, *, limit: int | None = None) -> int:
        definition = self._queue_definition(queue_name)
        processed = 0
        with self.channel() as channel:
            while limit is None or processed < limit:
                method, _properties, body = channel.basic_get(queue=definition.dlq_name, auto_ack=False)
                if method is None:
                    break
                payload = self._deserialize_dlq_payload(body)
                channel.basic_publish(
                    exchange=self.exchange,
                    routing_key=definition.name,
                    body=self._serialize(payload),
                    properties=BasicProperties(content_type="application/json", delivery_mode=2, headers={}),
                )
                channel.basic_ack(method.delivery_tag)
                processed += 1
                self.logger.info(
                    "queue_dlq_requeue",
                    "message moved from dlq",
                    queue=definition.name,
                    dlq=definition.dlq_name,
                )
        return processed

    def _republish(self, channel: BlockingChannel, queue_name: str, body: bytes, retry_count: int) -> None:
        channel.basic_publish(
            exchange=self.exchange,
            routing_key=queue_name,
            body=body,
            properties=BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                headers={"x-retry-count": retry_count},
            ),
        )
        self.logger.warning("queue_republish", "message republished for retry", queue=queue_name, retry_count=retry_count)

    def _publish_to_dlq(
        self,
        channel: BlockingChannel,
        queue_name: str,
        body: bytes,
        *,
        error_code: str,
        error_message: str,
        error_context: dict[str, Any] | None,
        retry_count: int,
    ) -> None:
        definition = self._queue_definition(queue_name)
        try:
            original_payload: Any = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            original_payload = {"raw_body": body.decode("utf-8", errors="replace")}
        payload = {
            "source_queue": queue_name,
            "failed_at": datetime.now(timezone.utc).isoformat(),
            "error_code": error_code,
            "error_message": error_message,
            "error_context": error_context or {},
            "retry_count": retry_count,
            "payload": original_payload,
        }
        channel.basic_publish(
            exchange=self.dlx_exchange,
            routing_key=definition.dlq_name,
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            properties=BasicProperties(content_type="application/json", delivery_mode=2),
        )
        self.logger.error(
            "queue_dlq_publish",
            "message published to dlq",
            queue=queue_name,
            dlq=definition.dlq_name,
            error_code=error_code,
            error_message=error_message,
            retry_count=retry_count,
        )

    def _queue_definition(self, queue_name: str) -> QueueDefinition:
        for definition in self.queues.values():
            if definition.name == queue_name:
                return definition
        raise ValueError(f"unknown queue: {queue_name}")

    @staticmethod
    def _serialize(payload: BaseModel | dict[str, Any]) -> bytes:
        if isinstance(payload, BaseModel):
            data = payload.model_dump(mode="json")
        else:
            data = payload
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _deserialize_dlq_payload(body: bytes) -> dict[str, Any]:
        data = json.loads(body.decode("utf-8"))
        if isinstance(data, dict) and "payload" in data and isinstance(data["payload"], dict):
            return data["payload"]
        if isinstance(data, dict):
            return data
        raise ValueError("invalid dlq payload")
