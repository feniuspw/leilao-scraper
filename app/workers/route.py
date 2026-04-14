from __future__ import annotations

import time

from pydantic import ValidationError

from app.db import PostgresDatabase
from app.entities import DiscoveredItemMessage
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient
from app.repositories.auction_items import AuctionItemRepository


class RouteWorker:
    def __init__(
        self,
        *,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
    ) -> None:
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.logger = get_logger("route_worker")

    def run_once(self, *, limit: int | None = None) -> int:
        started_at = time.monotonic()
        self.logger.info("worker_start", "worker started", worker="route", queue=self.queue.queues["discovered"].name)
        processed = self.queue.consume(
            self.queue.queues["discovered"].name,
            self.handle_message,
            limit=limit,
        )
        self.logger.info(
            "worker_end",
            "worker finished",
            worker="route",
            queue=self.queue.queues["discovered"].name,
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

        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            existing = repo.get_by_natural_key(
                source=message.source,
                auction_id=message.auction_id,
                item_id=message.item_id,
            )
            HeartbeatService(conn).mark_success(
                service_name="worker.route",
                component_type="worker",
                metadata={
                    "auction_id": message.auction_id,
                    "item_id": message.item_id,
                    "existing": existing is not None,
                },
            )
            conn.commit()

        queue_key = "update" if existing is not None else "route"
        self.queue.publish(self.queue.queues[queue_key].name, message)
        self.logger.info(
            "route_decision",
            "routed discovered item",
            auction_id=message.auction_id,
            item_id=message.item_id,
            existing=existing is not None,
            queue_target=self.queue.queues[queue_key].name,
        )
        self.logger.info(
            "message_handled",
            "route message handled",
            worker="route",
            auction_id=message.auction_id,
            item_id=message.item_id,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )

    def _mark_error(self, error_code: str, error_message: str) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_error(
                service_name="worker.route",
                component_type="worker",
                error_code=error_code,
                error_message=error_message,
            )
            conn.commit()
