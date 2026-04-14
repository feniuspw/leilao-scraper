from __future__ import annotations

import time

from pydantic import ValidationError

from app.db import PostgresDatabase
from app.entities import DiscoveredItemMessage, InsertItemMessage
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient, TransientWorkerError
from app.scrapers.client import ScraperClient
from app.scrapers.leiloesbr import LeiloesBrParser


class DetailWorker:
    def __init__(
        self,
        *,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
        client: ScraperClient | None = None,
        parser: LeiloesBrParser | None = None,
    ) -> None:
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.client = client or ScraperClient()
        self.parser = parser or LeiloesBrParser()
        self.logger = get_logger("detail_worker")

    def run_once(self, *, limit: int | None = None) -> int:
        started_at = time.monotonic()
        self.logger.info("worker_start", "worker started", worker="detail", queue=self.queue.queues["route"].name)
        processed = self.queue.consume(
            self.queue.queues["route"].name,
            self.handle_message,
            limit=limit,
        )
        self.logger.info(
            "worker_end",
            "worker finished",
            worker="detail",
            queue=self.queue.queues["route"].name,
            processed_messages=processed,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        return processed

    def handle_message(self, body: bytes) -> None:
        started_at = time.monotonic()
        try:
            message = DiscoveredItemMessage.model_validate_json(body)
        except ValidationError as exc:
            self._mark_error("invalid_discovered_message", "invalid discovered message")
            raise FatalWorkerError("invalid discovered message", error_code="invalid_discovered_message") from exc

        try:
            self.logger.info("detail_consume", "processing new item detail", auction_id=message.auction_id, item_id=message.item_id, queue=self.queue.queues["route"].name)
            fetch = self.client.fetch_text(message.url)
        except Exception as exc:  # pragma: no cover - network failures are integration tested
            self._mark_error("detail_fetch_failed", str(exc))
            raise TransientWorkerError("failed to fetch detail page", error_code="detail_fetch_failed") from exc

        detail = self.parser.parse_detail_page(fetch.html)
        persist_message = InsertItemMessage(
            **message.model_dump(),
            description=detail.description,
            gallery_urls=detail.gallery_urls,
        )
        self.queue.publish(self.queue.queues["insert"].name, persist_message)
        self._mark_success({"auction_id": message.auction_id, "item_id": message.item_id})
        self.logger.info(
            "detail_fetched",
            "published detailed item for insert",
            auction_id=message.auction_id,
            item_id=message.item_id,
            queue=self.queue.queues["insert"].name,
            has_description=detail.description is not None,
            gallery_count=len(detail.gallery_urls),
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        self.logger.info(
            "message_handled",
            "detail message handled",
            worker="detail",
            auction_id=message.auction_id,
            item_id=message.item_id,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )

    def _mark_success(self, metadata: dict[str, object]) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_success(service_name="worker.detail", component_type="worker", metadata=metadata)
            conn.commit()

    def _mark_error(self, error_code: str, error_message: str) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_error(
                service_name="worker.detail",
                component_type="worker",
                error_code=error_code,
                error_message=error_message,
            )
            conn.commit()
