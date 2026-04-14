from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from pika.spec import BasicProperties
from pydantic import ValidationError

from app.config import get_settings
from app.db import PostgresDatabase
from app.classification import ClaudeClassifier, FallbackClassifier, GeminiClassifier
from app.entities import ClassificationBatchInput, ClassificationQueueMessage, ClassificationResult, ClassificationStatus
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import FatalWorkerError, RabbitMQClient, TransientWorkerError
from app.repositories.auction_items import AuctionItemRepository


class ClassificationWorker:
    def __init__(
        self,
        *,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
        classifier: Any | None = None,
    ) -> None:
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.classifier = classifier or self._build_default_classifier()
        self.logger = get_logger("classify_worker")

    def run_once(self, *, limit: int | None = None, batch_size: int = 1) -> int:
        if batch_size <= 1:
            return self.queue.consume(
                self.queue.queues["classify"].name,
                self.handle_message,
                limit=limit,
            )
        return self._run_in_batches(limit=limit, batch_size=batch_size)

    def _run_in_batches(self, *, limit: int | None, batch_size: int) -> int:
        processed = 0
        queue_name = self.queue.queues["classify"].name
        with self.queue.channel() as channel:
            while limit is None or processed < limit:
                remaining = batch_size if limit is None else min(batch_size, limit - processed)
                deliveries: list[tuple[Any, BasicProperties | None, bytes]] = []
                while len(deliveries) < remaining:
                    method, properties, body = channel.basic_get(queue=queue_name, auto_ack=False)
                    if method is None:
                        break
                    deliveries.append((method, properties, body))
                if not deliveries:
                    break
                self._handle_delivery_batch(channel, queue_name, deliveries)
                processed += len(deliveries)
        return processed

    def handle_message(self, body: bytes) -> None:
        attempted_at = datetime.now(timezone.utc)
        try:
            message = ClassificationQueueMessage.model_validate_json(body)
        except ValidationError as exc:
            raise FatalWorkerError(
                "invalid classify message",
                error_code="invalid_classify_message",
                context={"exception_type": type(exc).__name__},
            ) from exc

        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            record = repo.get_by_id(message.item_db_id)
            if record is None:
                HeartbeatService(conn).mark_error(
                    service_name="worker.classify",
                    component_type="worker",
                    error_code="classification_item_not_found",
                    error_message="item not found for classification",
                    metadata={"item_db_id": message.item_db_id},
                )
                conn.commit()
                raise FatalWorkerError(
                    "item not found for classification",
                    error_code="classification_item_not_found",
                    context={"item_db_id": message.item_db_id},
                )

            try:
                self.logger.info(
                    "classification_start",
                    "starting classification",
                    item_db_id=record.id,
                    title_preview=self._title_preview(record.title),
                    queue=self.queue.queues["classify"].name,
                    primary_backend="gemini",
                    fallback_backend="claude",
                    primary_cooldown_remaining=self._primary_cooldown_remaining(),
                )
                result = self._classify_one(record.title, record.description)
            except Exception as exc:
                error_message = str(exc) or "classification failed"
                classifier_backend = self._current_backend()
                error_context = {
                    "item_db_id": record.id,
                    "title": record.title,
                    "url": record.url,
                    "exception_type": type(exc).__name__,
                    "classifier_backend": classifier_backend,
                }
                repo.update_classification_status(
                    item_db_id=record.id,
                    status=ClassificationStatus.ERROR,
                    updated_at=attempted_at,
                    attempted_at=attempted_at,
                    error_code="classifier_execution_failed",
                    error_message=error_message,
                    error_context=error_context,
                )
                HeartbeatService(conn).mark_error(
                    service_name="worker.classify",
                    component_type="worker",
                    error_code="classifier_execution_failed",
                    error_message=error_message,
                    metadata=error_context,
                )
                conn.commit()
                self.logger.error(
                    "classification_execution_error",
                    "classifier execution failed",
                    item_db_id=record.id,
                    title_preview=self._title_preview(record.title),
                    classifier_backend=classifier_backend,
                    error_code="classifier_execution_failed",
                    error_message=error_message,
                )
                raise TransientWorkerError(
                    error_message,
                    error_code="classifier_execution_failed",
                    context=error_context,
                ) from exc

            if result.status == "error":
                classifier_backend = self._current_backend()
                error_context = {
                    "item_db_id": record.id,
                    "title": record.title,
                    "url": record.url,
                    "reason": result.reason,
                    "classifier_backend": classifier_backend,
                }
                repo.update_classification_status(
                    item_db_id=record.id,
                    status=ClassificationStatus.ERROR,
                    updated_at=attempted_at,
                    attempted_at=attempted_at,
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                    error_context=error_context,
                )
                HeartbeatService(conn).mark_error(
                    service_name="worker.classify",
                    component_type="worker",
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                    metadata=error_context,
                )
                conn.commit()
                self.logger.error(
                    "classification_semantic_error",
                    "classification returned error payload",
                    item_db_id=record.id,
                    title_preview=self._title_preview(record.title),
                    classifier_backend=classifier_backend,
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                )
                raise FatalWorkerError(
                    result.reason,
                    error_code=result.error_code or "classification_error",
                    context=error_context,
                )

            repo.update_classification_result(
                item_db_id=record.id,
                category=result.category or "unknown",
                subcategory=result.subcategory or "unknown",
                attributes_json=result.attributes_json,
                status=ClassificationStatus.CLASSIFIED,
                updated_at=attempted_at,
            )
            HeartbeatService(conn).mark_success(
                service_name="worker.classify",
                component_type="worker",
                metadata={"item_db_id": record.id, "category": result.category, "subcategory": result.subcategory},
            )
            conn.commit()
            self.logger.info(
                "classification_success",
                "item classified successfully",
                item_db_id=record.id,
                title_preview=self._title_preview(record.title),
                classifier_backend=self._current_backend(),
                category=result.category,
                subcategory=result.subcategory,
            )

    def _handle_delivery_batch(
        self,
        channel: Any,
        queue_name: str,
        deliveries: list[tuple[Any, BasicProperties | None, bytes]],
    ) -> None:
        attempted_at = datetime.now(timezone.utc)
        jobs: list[dict[str, Any]] = []
        for method, properties, body in deliveries:
            try:
                message = ClassificationQueueMessage.model_validate_json(body)
            except ValidationError as exc:
                self._publish_fatal(
                    channel,
                    queue_name,
                    method.delivery_tag,
                    body,
                    retry_count=self._retry_count(properties),
                    error_code="invalid_classify_message",
                    error_message="invalid classify message",
                    error_context={"exception_type": type(exc).__name__},
                )
                continue

            with self.database.connection() as conn:
                repo = AuctionItemRepository(conn)
                record = repo.get_by_id(message.item_db_id)
                if record is None:
                    HeartbeatService(conn).mark_error(
                        service_name="worker.classify",
                        component_type="worker",
                        error_code="classification_item_not_found",
                        error_message="item not found for classification",
                        metadata={"item_db_id": message.item_db_id},
                    )
                    conn.commit()
                    self._publish_fatal(
                        channel,
                        queue_name,
                        method.delivery_tag,
                        body,
                        retry_count=self._retry_count(properties),
                        error_code="classification_item_not_found",
                        error_message="item not found for classification",
                        error_context={"item_db_id": message.item_db_id},
                    )
                    continue

            jobs.append(
                {
                    "method": method,
                    "properties": properties,
                    "body": body,
                    "record": record,
                }
            )

        if not jobs:
            return

        for job in jobs:
            record = job["record"]
            self.logger.info(
                "classification_start",
                "starting classification",
                item_db_id=record.id,
                title_preview=self._title_preview(record.title),
                queue=queue_name,
                primary_backend="gemini",
                fallback_backend="claude",
                primary_cooldown_remaining=self._primary_cooldown_remaining(),
                batch_size=len(jobs),
            )

        try:
            results = self._classify_many(
                [
                    ClassificationBatchInput(
                        item_db_id=job["record"].id,
                        title=job["record"].title,
                        description=job["record"].description,
                    )
                    for job in jobs
                ]
            )
        except Exception as exc:
            for job in jobs:
                self._handle_transient_classification_error(
                    channel=channel,
                    queue_name=queue_name,
                    method=job["method"],
                    properties=job["properties"],
                    body=job["body"],
                    record=job["record"],
                    attempted_at=attempted_at,
                    exc=exc,
                )
            return

        if len(results) != len(jobs):
            raise RuntimeError(f"batch classifier returned {len(results)} results for {len(jobs)} items")
        for job, result in zip(jobs, results):
            self._finalize_result(
                channel=channel,
                queue_name=queue_name,
                method=job["method"],
                properties=job["properties"],
                body=job["body"],
                record=job["record"],
                result=result,
                attempted_at=attempted_at,
            )

    @staticmethod
    def _build_default_classifier() -> FallbackClassifier:
        settings = get_settings()
        primary_client = GeminiClassifier(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
        fallback_client = ClaudeClassifier(
            claude_command=settings.claude_command,
            model=settings.claude_model,
        )
        return FallbackClassifier(
            primary=primary_client.classify,
            fallback=fallback_client,
            primary_name="gemini",
            fallback_name="claude",
            min_interval_seconds=settings.classifier_call_interval_seconds,
            primary_rate_limit_cooldown_count=settings.classifier_primary_rate_limit_cooldown_count,
        )

    def _classify_many(self, items: list[ClassificationBatchInput]) -> list[ClassificationResult]:
        owner = getattr(self.classifier, "__self__", self.classifier)
        if hasattr(owner, "classify_many"):
            return owner.classify_many(items)
        return [self._classify_one(item.title, item.description) for item in items]

    def _classify_one(self, title: str, description: str | None = None) -> ClassificationResult:
        if hasattr(self.classifier, "classify"):
            return self.classifier.classify(title, description)
        return self.classifier(title, description)

    def _current_backend(self) -> str | None:
        owner = getattr(self.classifier, "__self__", self.classifier)
        return getattr(owner, "last_backend_used", None)

    def _primary_cooldown_remaining(self) -> int | None:
        owner = getattr(self.classifier, "__self__", self.classifier)
        return getattr(owner, "primary_cooldown_remaining", None)

    @staticmethod
    def _title_preview(title: str, limit: int = 100) -> str:
        normalized = " ".join(title.split())
        if len(normalized) <= limit:
            return normalized
        return normalized[: limit - 3] + "..."

    @staticmethod
    def _retry_count(properties: BasicProperties | None) -> int:
        headers = dict((properties.headers or {})) if properties else {}
        return int(headers.get("x-retry-count", 0))

    def _publish_fatal(
        self,
        channel: Any,
        queue_name: str,
        delivery_tag: Any,
        body: bytes,
        *,
        retry_count: int,
        error_code: str,
        error_message: str,
        error_context: dict[str, Any],
    ) -> None:
        self.logger.error(
            "queue_consume_fatal_error",
            "fatal worker failure",
            queue=queue_name,
            retry_count=retry_count,
            error_code=error_code,
            error_message=error_message,
        )
        self.queue._publish_to_dlq(
            channel,
            queue_name,
            body,
            error_code=error_code,
            error_message=error_message,
            error_context=error_context,
            retry_count=retry_count,
        )
        channel.basic_ack(delivery_tag)

    def _handle_transient_classification_error(
        self,
        *,
        channel: Any,
        queue_name: str,
        method: Any,
        properties: BasicProperties | None,
        body: bytes,
        record: Any,
        attempted_at: datetime,
        exc: Exception,
    ) -> None:
        retry_count = self._retry_count(properties)
        error_message = str(exc) or "classification failed"
        classifier_backend = self._current_backend()
        error_context = {
            "item_db_id": record.id,
            "title": record.title,
            "url": record.url,
            "exception_type": type(exc).__name__,
            "classifier_backend": classifier_backend,
        }
        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            repo.update_classification_status(
                item_db_id=record.id,
                status=ClassificationStatus.ERROR,
                updated_at=attempted_at,
                attempted_at=attempted_at,
                error_code="classifier_execution_failed",
                error_message=error_message,
                error_context=error_context,
            )
            HeartbeatService(conn).mark_error(
                service_name="worker.classify",
                component_type="worker",
                error_code="classifier_execution_failed",
                error_message=error_message,
                metadata=error_context,
            )
            conn.commit()
        self.logger.error(
            "classification_execution_error",
            "classifier execution failed",
            item_db_id=record.id,
            title_preview=self._title_preview(record.title),
            classifier_backend=classifier_backend,
            error_code="classifier_execution_failed",
            error_message=error_message,
        )
        self.logger.warning(
            "queue_consume_transient_error",
            "transient worker failure",
            queue=queue_name,
            retry_count=retry_count,
            error_code="classifier_execution_failed",
            error_message=error_message,
        )
        if retry_count < self.queue.max_retries:
            self.queue._republish(channel, queue_name, body, retry_count + 1)
        else:
            self.queue._publish_to_dlq(
                channel,
                queue_name,
                body,
                error_code="classifier_execution_failed",
                error_message=error_message,
                error_context=error_context,
                retry_count=retry_count,
            )
        channel.basic_ack(method.delivery_tag)

    def _finalize_result(
        self,
        *,
        channel: Any,
        queue_name: str,
        method: Any,
        properties: BasicProperties | None,
        body: bytes,
        record: Any,
        result: ClassificationResult,
        attempted_at: datetime,
    ) -> None:
        retry_count = self._retry_count(properties)
        with self.database.connection() as conn:
            repo = AuctionItemRepository(conn)
            if result.status == "error":
                classifier_backend = self._current_backend()
                error_context = {
                    "item_db_id": record.id,
                    "title": record.title,
                    "url": record.url,
                    "reason": result.reason,
                    "classifier_backend": classifier_backend,
                }
                repo.update_classification_status(
                    item_db_id=record.id,
                    status=ClassificationStatus.ERROR,
                    updated_at=attempted_at,
                    attempted_at=attempted_at,
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                    error_context=error_context,
                )
                HeartbeatService(conn).mark_error(
                    service_name="worker.classify",
                    component_type="worker",
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                    metadata=error_context,
                )
                conn.commit()
                self.logger.error(
                    "classification_semantic_error",
                    "classification returned error payload",
                    item_db_id=record.id,
                    title_preview=self._title_preview(record.title),
                    classifier_backend=classifier_backend,
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                )
                self._publish_fatal(
                    channel,
                    queue_name,
                    method.delivery_tag,
                    body,
                    retry_count=retry_count,
                    error_code=result.error_code or "classification_error",
                    error_message=result.reason,
                    error_context=error_context,
                )
                return

            repo.update_classification_result(
                item_db_id=record.id,
                category=result.category or "unknown",
                subcategory=result.subcategory or "unknown",
                attributes_json=result.attributes_json,
                status=ClassificationStatus.CLASSIFIED,
                updated_at=attempted_at,
            )
            HeartbeatService(conn).mark_success(
                service_name="worker.classify",
                component_type="worker",
                metadata={"item_db_id": record.id, "category": result.category, "subcategory": result.subcategory},
            )
            conn.commit()
        channel.basic_ack(method.delivery_tag)
        self.logger.info(
            "classification_success",
            "item classified successfully",
            item_db_id=record.id,
            title_preview=self._title_preview(record.title),
            classifier_backend=self._current_backend(),
            category=result.category,
            subcategory=result.subcategory,
        )
        self.logger.info(
            "queue_consume_success",
            "message processed",
            queue=queue_name,
            retry_count=retry_count,
        )
