from __future__ import annotations

import time

from pydantic import ValidationError

from app.db import PostgresDatabase
from app.entities import ClassificationQueueMessage, InsertItemMessage
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient
from app.repositories.auction_items import AuctionItemPriceHistoryRepository, AuctionItemRepository
from app.scrapers.normalizers import compute_content_hash


class PersistWorker:
    def __init__(
        self,
        *,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
    ) -> None:
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.logger = get_logger("persist_worker")

    def run_once(self, *, limit: int | None = None) -> int:
        started_at = time.monotonic()
        self.logger.info("worker_start", "worker started", worker="persist", queue=self.queue.queues["insert"].name)
        processed = self.queue.consume(
            self.queue.queues["insert"].name,
            self.handle_message,
            limit=limit,
        )
        self.logger.info(
            "worker_end",
            "worker finished",
            worker="persist",
            queue=self.queue.queues["insert"].name,
            processed_messages=processed,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        return processed

    def handle_message(self, body: bytes) -> None:
        started_at = time.monotonic()
        try:
            message = InsertItemMessage.model_validate_json(body)
        except ValidationError as exc:
            self._mark_error("invalid_persist_message", "invalid persist message")
            raise FatalWorkerError("invalid persist message", error_code="invalid_persist_message") from exc

        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            price_history = AuctionItemPriceHistoryRepository(conn)
            existing = repo.get_by_natural_key(
                source=message.source,
                auction_id=message.auction_id,
                item_id=message.item_id,
            )
            new_hash = compute_content_hash(message.price, message.bid_count, message.state)
            record = repo.upsert(
                message.to_upsert(
                    description=message.description,
                    gallery_urls=message.gallery_urls,
                    content_hash=new_hash,
                )
            )
            if existing is None or existing.price != record.price:
                price_history.insert(
                    auction_item_id=record.id,
                    price=record.price,
                    bid_count=record.bid_count,
                    observed_at=message.observed_at,
                )
            HeartbeatService(conn).mark_success(
                service_name="worker.persist",
                component_type="worker",
                metadata={
                    "item_db_id": record.id,
                    "auction_id": record.auction_id,
                    "item_id": record.item_id,
                },
            )
            conn.commit()
        self.logger.info(
            "persist_insert",
            "item persisted",
            item_db_id=record.id,
            auction_id=record.auction_id,
            item_id=record.item_id,
            existing=existing is not None,
            categoria_id=record.categoria_id,
        )
        if existing is None or existing.price != record.price:
            self.logger.info(
                "persist_price_history",
                "price history appended",
                auction_item_id=record.id,
                old_price=None if existing is None else existing.price,
                new_price=record.price,
            )

        if existing is None:
            self.queue.publish(
                self.queue.queues["classify"].name,
                ClassificationQueueMessage(item_db_id=record.id),
            )
            self.logger.info(
                "persist_enqueue_classify",
                "classification queued",
                item_db_id=record.id,
                queue=self.queue.queues["classify"].name,
            )
        self.logger.info(
            "message_handled",
            "persist message handled",
            worker="persist",
            auction_id=message.auction_id,
            item_id=message.item_id,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )

    def _mark_error(self, error_code: str, error_message: str) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_error(
                service_name="worker.persist",
                component_type="worker",
                error_code=error_code,
                error_message=error_message,
            )
            conn.commit()
