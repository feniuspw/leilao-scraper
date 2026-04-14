from __future__ import annotations

import time

from pydantic import ValidationError

from app.db import PostgresDatabase
from app.entities import DiscoveredItemMessage
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient
from app.repositories.auction_items import AuctionItemRepository
from app.scrapers.normalizers import compute_content_hash


class UpdateWorker:
    def __init__(
        self,
        *,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
    ) -> None:
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.logger = get_logger("update_worker")

    def run_once(self, *, limit: int | None = None) -> int:
        started_at = time.monotonic()
        self.logger.info("worker_start", "worker started", worker="update", queue=self.queue.queues["update"].name)
        processed = self.queue.consume(
            self.queue.queues["update"].name,
            self.handle_message,
            limit=limit,
        )
        self.logger.info(
            "worker_end",
            "worker finished",
            worker="update",
            queue=self.queue.queues["update"].name,
            processed_messages=processed,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        return processed

    def handle_message(self, body: bytes) -> None:
        started_at = time.monotonic()
        try:
            message = DiscoveredItemMessage.model_validate_json(body)
        except ValidationError as exc:
            self._mark_error("invalid_update_message", "invalid update message")
            raise FatalWorkerError("invalid update message", error_code="invalid_update_message") from exc

        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            existing = repo.get_by_natural_key(
                source=message.source,
                auction_id=message.auction_id,
                item_id=message.item_id,
            )
            if existing is None:
                HeartbeatService(conn).mark_error(
                    service_name="worker.update",
                    component_type="worker",
                    error_code="update_item_not_found",
                    error_message="item not found for update",
                    metadata={"auction_id": message.auction_id, "item_id": message.item_id},
                )
                conn.commit()
                raise FatalWorkerError("item not found for update", error_code="update_item_not_found")

            new_hash = compute_content_hash(message.price, message.bid_count, message.state)
            if existing.content_hash == new_hash:
                HeartbeatService(conn).mark_success(
                    service_name="worker.update",
                    component_type="worker",
                    metadata={
                        "auction_id": message.auction_id,
                        "item_id": message.item_id,
                        "content_hash": new_hash,
                        "skipped": True,
                    },
                )
                conn.commit()
                self.logger.info(
                    "update_skip",
                    "content unchanged, skipping upsert",
                    auction_id=message.auction_id,
                    item_id=message.item_id,
                    content_hash=new_hash,
                )
                self.logger.info(
                    "message_handled",
                    "update message handled",
                    worker="update",
                    auction_id=message.auction_id,
                    item_id=message.item_id,
                    duration_ms=int((time.monotonic() - started_at) * 1000),
                )
                return

            record = repo.upsert(
                message.to_upsert(
                    description=existing.description,
                    gallery_urls=existing.gallery_urls,
                    content_hash=new_hash,
                ).model_copy(
                    update={
                        "category": existing.category,
                        "subcategory": existing.subcategory,
                        "attributes_json": existing.attributes_json,
                        "classification_status": existing.classification_status,
                        "classification_error_code": existing.classification_error_code,
                        "classification_error_message": existing.classification_error_message,
                        "classification_error_context": existing.classification_error_context,
                    }
                )
            )
            HeartbeatService(conn).mark_success(
                service_name="worker.update",
                component_type="worker",
                metadata={
                    "item_db_id": record.id,
                    "auction_id": record.auction_id,
                    "item_id": record.item_id,
                },
            )
            conn.commit()

        self.logger.info(
            "update_applied",
            "existing item updated",
            item_db_id=record.id,
            auction_id=record.auction_id,
            item_id=record.item_id,
            content_hash=new_hash,
            price_changed=existing.price != record.price,
        )
        self.logger.info(
            "message_handled",
            "update message handled",
            worker="update",
            auction_id=message.auction_id,
            item_id=message.item_id,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )

    def _mark_error(self, error_code: str, error_message: str) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_error(
                service_name="worker.update",
                component_type="worker",
                error_code=error_code,
                error_message=error_message,
            )
            conn.commit()
