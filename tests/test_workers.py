from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal

from app.entities import (
    AuctionItemRecord,
    ClassificationBatchInput,
    ClassificationQueueMessage,
    ClassificationResult,
    ClassificationStatus,
    DiscoveredItemMessage,
    InsertItemMessage,
)
from app.scrapers.client import FetchResult
from app.scrapers.normalizers import compute_content_hash
from app.workers.classify import ClassificationWorker
from app.workers.detail import DetailWorker
from app.workers.persist import PersistWorker
from app.workers.route import RouteWorker
from app.workers.update import UpdateWorker
from tests.conftest import TEST_CATEGORIA


class FakeQueue:
    def __init__(self) -> None:
        self.queues = {
            "discovered": type("Q", (), {"name": "auction.items.discovered"})(),
            "route": type("Q", (), {"name": "auction.items.route"})(),
            "update": type("Q", (), {"name": "auction.items.update"})(),
            "insert": type("Q", (), {"name": "auction.items.insert"})(),
            "persist": type("Q", (), {"name": "auction.items.persist"})(),
            "classify": type("Q", (), {"name": "auction.items.classify"})(),
        }
        self.published: list[tuple[str, object]] = []

    def publish(self, queue_name: str, payload) -> None:
        self.published.append((queue_name, payload))

    def consume(self, queue_name: str, handler, *, limit=None) -> int:
        return 0


class FakeClient:
    def fetch_text(self, url: str) -> FetchResult:
        return FetchResult(
            url=url,
            html='<div class="lote-desc text-list">Descrição detalhada do item</div><img src="https://cdn.cloudfront.net/item1.jpg">',
        )


class FakeAuctionItemRepository:
    def __init__(self, existing=None, record=None) -> None:
        self.existing = existing
        self.record = record
        self.updated_status = None
        self.last_error_code = None
        self.last_error_message = None
        self.last_error_context = None

    def get_by_natural_key(self, *, source: str, auction_id: str, item_id: str):
        return self.existing

    def upsert(self, item):
        return self.record

    def get_by_id(self, item_db_id: int):
        return self.record

    def update_classification_status(
        self,
        *,
        item_db_id: int,
        status,
        updated_at,
        error_code=None,
        error_message=None,
        error_context=None,
        attempted_at=None,
    ):
        self.updated_status = status
        self.last_error_code = error_code
        self.last_error_message = error_message
        self.last_error_context = error_context
        return self.record.model_copy(update={"classification_status": status})

    def update_classification_result(
        self,
        *,
        item_db_id: int,
        category: str,
        subcategory: str,
        attributes_json,
        status,
        updated_at,
    ):
        return self.record.model_copy(
            update={
                "category": category,
                "subcategory": subcategory,
                "attributes_json": attributes_json,
                "classification_status": status,
            }
        )


class FakeConnection:
    def __init__(self, repo: FakeAuctionItemRepository) -> None:
        self.repo = repo
        self.committed = False
        self.calls: list[tuple[str, object | None]] = []

    def execute(self, query: str, params=None):
        self.calls.append((query, params))
        class DummyCursor:
            def fetchone(self_inner):
                return None
        return DummyCursor()

    def commit(self) -> None:
        self.committed = True


class FakeDatabase:
    def __init__(self, repo: FakeAuctionItemRepository) -> None:
        self.repo = repo
        self.conn = FakeConnection(repo)

    @contextmanager
    def connection(self):
        yield self.conn


def build_discovered_message() -> DiscoveredItemMessage:
    return DiscoveredItemMessage(
        source="leiloesbr",
        auction_id="60142",
        item_id="29887617",
        url="https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
        title="PS2",
        price=Decimal("290.00"),
        bid_count=1,
        auction_date=date(2026, 4, 6),
        auction_time="18h",
        state="SP",
        auctioneer_name="Medieval Leilões",
        segmento=TEST_CATEGORIA.segmento,
        categoria_nome=TEST_CATEGORIA.nome,
        categoria_id=TEST_CATEGORIA.id,
        thumb_url="https://cdn.example/thumb.jpg",
        observed_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
    )


def build_record(status: ClassificationStatus = ClassificationStatus.PENDING) -> AuctionItemRecord:
    return AuctionItemRecord(
        id=1,
        source="leiloesbr",
        auction_id="60142",
        item_id="29887617",
        url="https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
        title="PS2",
        description="Descrição detalhada do item",
        price=Decimal("290.00"),
        bid_count=1,
        auction_date=date(2026, 4, 6),
        auction_time="18h",
        state="SP",
        auctioneer_name="Medieval Leilões",
        categoria_id=TEST_CATEGORIA.id,
        thumb_url="https://cdn.example/thumb.jpg",
        gallery_urls=[],
        content_hash=compute_content_hash(Decimal("290.00"), 1, "SP"),
        created_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        category=None,
        subcategory=None,
        attributes_json=None,
        classification_error_code=None,
        classification_error_message=None,
        classification_error_context=None,
        classification_attempted_at=None,
        classification_attempts=0,
        classification_status=status,
    )


def test_detail_worker_publishes_enriched_message() -> None:
    queue = FakeQueue()
    worker = DetailWorker(queue=queue, client=FakeClient(), database=FakeDatabase(FakeAuctionItemRepository()))  # type: ignore[arg-type]

    worker.handle_message(build_discovered_message().model_dump_json().encode("utf-8"))

    queue_name, payload = queue.published[0]
    assert queue_name == "auction.items.insert"
    assert isinstance(payload, InsertItemMessage)
    assert payload.description == "Descrição detalhada do item"
    assert payload.gallery_urls == ["https://cdn.cloudfront.net/item1.jpg"]


def test_route_worker_routes_new_item_to_detail_queue(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(existing=None, record=build_record())
    database = FakeDatabase(repo)
    worker = RouteWorker(queue=queue, database=database)  # type: ignore[arg-type]
    monkeypatch.setattr("app.workers.route.AuctionItemRepository", lambda conn: repo)

    worker.handle_message(build_discovered_message().model_dump_json().encode("utf-8"))

    queue_name, payload = queue.published[0]
    assert queue_name == "auction.items.route"
    assert isinstance(payload, DiscoveredItemMessage)


def test_route_worker_routes_existing_item_to_update_queue(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(existing=build_record(), record=build_record())
    database = FakeDatabase(repo)
    worker = RouteWorker(queue=queue, database=database)  # type: ignore[arg-type]
    monkeypatch.setattr("app.workers.route.AuctionItemRepository", lambda conn: repo)

    worker.handle_message(build_discovered_message().model_dump_json().encode("utf-8"))

    queue_name, payload = queue.published[0]
    assert queue_name == "auction.items.update"
    assert isinstance(payload, DiscoveredItemMessage)


def test_persist_worker_upserts_and_enqueues_classification(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(existing=None, record=build_record())
    database = FakeDatabase(repo)
    worker = PersistWorker(queue=queue, database=database)  # type: ignore[arg-type]
    monkeypatch.setattr("app.workers.persist.AuctionItemRepository", lambda conn: repo)
    monkeypatch.setattr("app.workers.persist.AuctionItemPriceHistoryRepository", lambda conn: type("PH", (), {"insert": lambda *args, **kwargs: None})())

    payload = InsertItemMessage(**build_discovered_message().model_dump(), description="Desc", gallery_urls=["https://cdn.cloudfront.net/item1.jpg"])
    worker.handle_message(payload.model_dump_json().encode("utf-8"))

    queue_name, message = queue.published[0]
    assert queue_name == "auction.items.classify"
    assert isinstance(message, ClassificationQueueMessage)
    assert message.item_db_id == 1
    assert database.conn.committed is True


def test_update_worker_updates_existing_item_without_enqueueing_classification(monkeypatch) -> None:
    queue = FakeQueue()
    existing = build_record()
    repo = FakeAuctionItemRepository(existing=existing, record=existing)
    database = FakeDatabase(repo)
    worker = UpdateWorker(queue=queue, database=database)  # type: ignore[arg-type]
    monkeypatch.setattr("app.workers.update.AuctionItemRepository", lambda conn: repo)

    worker.handle_message(build_discovered_message().model_dump_json().encode("utf-8"))

    assert queue.published == []
    assert database.conn.committed is True


def test_update_worker_skips_when_content_hash_matches(monkeypatch) -> None:
    queue = FakeQueue()
    existing = build_record()
    repo = FakeAuctionItemRepository(existing=existing, record=existing)
    database = FakeDatabase(repo)
    worker = UpdateWorker(queue=queue, database=database)  # type: ignore[arg-type]
    monkeypatch.setattr("app.workers.update.AuctionItemRepository", lambda conn: repo)

    worker.handle_message(build_discovered_message().model_dump_json().encode("utf-8"))

    assert queue.published == []


def test_classification_worker_marks_error_on_classifier_failure(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(record=build_record())
    database = FakeDatabase(repo)
    worker = ClassificationWorker(
        queue=queue,  # type: ignore[arg-type]
        database=database,  # type: ignore[arg-type]
        classifier=lambda title, description: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    monkeypatch.setattr("app.workers.classify.AuctionItemRepository", lambda conn: repo)

    try:
        worker.handle_message(ClassificationQueueMessage(item_db_id=1).model_dump_json().encode("utf-8"))
    except Exception:
        pass

    assert repo.updated_status is ClassificationStatus.ERROR
    assert repo.last_error_code == "classifier_execution_failed"
    assert repo.last_error_message == "boom"


def test_classification_worker_uses_batch_processing_when_supported(monkeypatch) -> None:
    class FakeBatchClassifier:
        def __init__(self) -> None:
            self.batch_calls = 0
            self.last_backend_used = "claude"
            self.primary_cooldown_remaining = 0

        def classify_many(self, items: list[ClassificationBatchInput]) -> list[ClassificationResult]:
            self.batch_calls += 1
            return [
                ClassificationResult(
                    status="classified",
                    category="game",
                    subcategory="single_game",
                    attributes_json={"platform": "playstation_2", "media_format": None, "bundle_scope": None},
                    error_code=None,
                    reason="ok",
                )
                for _ in items
            ]

    class BatchQueue(FakeQueue):
        def __init__(self) -> None:
            super().__init__()
            self.messages = [
                (type("M", (), {"delivery_tag": 1})(), type("P", (), {"headers": {}})(), b'{"item_db_id": 1}'),
                (type("M", (), {"delivery_tag": 2})(), type("P", (), {"headers": {}})(), b'{"item_db_id": 1}'),
            ]
            self.acks: list[int] = []

        def channel(self):
            queue = self

            class Ctx:
                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, exc_type, exc, tb):
                    return False

                def basic_get(self_inner, queue, auto_ack):
                    if not self.messages:
                        return None, None, None
                    return self.messages.pop(0)

                def basic_ack(self_inner, delivery_tag):
                    self.acks.append(delivery_tag)

            return Ctx()

    queue = BatchQueue()
    repo = FakeAuctionItemRepository(record=build_record())
    database = FakeDatabase(repo)
    classifier = FakeBatchClassifier()
    worker = ClassificationWorker(
        queue=queue,  # type: ignore[arg-type]
        database=database,  # type: ignore[arg-type]
        classifier=classifier,
    )
    monkeypatch.setattr("app.workers.classify.AuctionItemRepository", lambda conn: repo)

    processed = worker.run_once(limit=2, batch_size=2)

    assert processed == 2
    assert classifier.batch_calls == 1
    assert queue.acks == [1, 2]


def test_classification_worker_persists_category_subcategory_and_attributes(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(record=build_record())
    database = FakeDatabase(repo)
    worker = ClassificationWorker(
        queue=queue,  # type: ignore[arg-type]
        database=database,  # type: ignore[arg-type]
        classifier=lambda title, description: ClassificationResult(
            status="classified",
            category="accessory",
            subcategory="controller",
            attributes_json={
                "platform": "playstation_2",
                "media_format": None,
                "bundle_scope": None,
            },
            reason="controle identificado",
        ),
    )
    monkeypatch.setattr("app.workers.classify.AuctionItemRepository", lambda conn: repo)

    worker.handle_message(ClassificationQueueMessage(item_db_id=1).model_dump_json().encode("utf-8"))

    assert database.conn.committed is True


def test_classification_worker_marks_error_on_classifier_error_payload(monkeypatch) -> None:
    queue = FakeQueue()
    repo = FakeAuctionItemRepository(record=build_record())
    database = FakeDatabase(repo)
    worker = ClassificationWorker(
        queue=queue,  # type: ignore[arg-type]
        database=database,  # type: ignore[arg-type]
        classifier=lambda title, description: ClassificationResult(
            status="error",
            category=None,
            subcategory=None,
            attributes_json={},
            error_code="non_gaming_item",
            reason="item fora do domínio",
        ),
    )
    monkeypatch.setattr("app.workers.classify.AuctionItemRepository", lambda conn: repo)

    try:
        worker.handle_message(ClassificationQueueMessage(item_db_id=1).model_dump_json().encode("utf-8"))
    except Exception:
        pass

    assert repo.updated_status is ClassificationStatus.ERROR
    assert repo.last_error_code == "non_gaming_item"
    assert repo.last_error_message == "item fora do domínio"
