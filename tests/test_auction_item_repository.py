from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from app.entities import AuctionItemUpsert, ClassificationStatus
from app.repositories.auction_items import AuctionItemRepository
from app.scrapers.normalizers import compute_content_hash
from tests.conftest import TEST_CATEGORIA


class FakeCursor:
    def __init__(self, *, one=None) -> None:
        self._one = one

    def fetchone(self):
        return self._one


class FakeConnection:
    def __init__(self, cursors: list[FakeCursor] | None = None) -> None:
        self.cursors = cursors or []
        self.calls: list[tuple[str, object]] = []

    def execute(self, query: str, params):
        self.calls.append((query, params))
        return self.cursors.pop(0)


def build_item() -> AuctionItemUpsert:
    return AuctionItemUpsert(
        source="leiloesbr",
        auction_id="60142",
        item_id="29887617",
        url="https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
        title="PS2",
        description="Console",
        price=Decimal("290.00"),
        bid_count=1,
        auction_date=date(2026, 4, 6),
        auction_time="18h",
        state="SP",
        auctioneer_name="Medieval Leilões",
        categoria_id=TEST_CATEGORIA.id,
        thumb_url="https://cdn.example/thumb.jpg",
        gallery_urls=["https://cdn.example/gallery.jpg"],
        content_hash=compute_content_hash(Decimal("290.00"), 1, "SP"),
        observed_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
    )


def build_row() -> dict[str, object]:
    return {
        "id": 1,
        "source": "leiloesbr",
        "auction_id": "60142",
        "item_id": "29887617",
        "url": "https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
        "title": "PS2",
        "description": "Console",
        "price": Decimal("290.00"),
        "bid_count": 1,
        "auction_date": date(2026, 4, 6),
        "auction_time": "18h",
        "state": "SP",
        "auctioneer_name": "Medieval Leilões",
        "categoria_id": TEST_CATEGORIA.id,
        "thumb_url": "https://cdn.example/thumb.jpg",
        "gallery_urls": ["https://cdn.example/gallery.jpg"],
        "content_hash": "abc123",
        "created_at": datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        "last_seen_at": datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
        "category": None,
        "subcategory": None,
        "attributes_json": None,
        "classification_error_code": None,
        "classification_error_message": None,
        "classification_error_context": None,
        "classification_attempted_at": None,
        "classification_attempts": 0,
        "classification_status": "pending",
    }


def test_upsert_uses_natural_key_and_pending_classification_status() -> None:
    conn = FakeConnection([FakeCursor(one=build_row())])
    repo = AuctionItemRepository(conn)  # type: ignore[arg-type]

    record = repo.upsert(build_item())

    assert record.id == 1
    query, params = conn.calls[0]
    assert "ON CONFLICT (source, auction_id, item_id)" in query
    assert "updated_at = CASE" in query
    assert params["classification_status"] == "pending"
    assert params["attributes_json"] is None
    assert params["gallery_urls"] == ["https://cdn.example/gallery.jpg"]


def test_get_by_natural_key_queries_expected_columns() -> None:
    conn = FakeConnection([FakeCursor(one=build_row())])
    repo = AuctionItemRepository(conn)  # type: ignore[arg-type]

    record = repo.get_by_natural_key(source="leiloesbr", auction_id="60142", item_id="29887617")

    assert record is not None
    query, params = conn.calls[0]
    assert "WHERE source = %s AND auction_id = %s AND item_id = %s" in query
    assert params == ("leiloesbr", "60142", "29887617")


def test_update_classification_status_updates_status_and_timestamp() -> None:
    row = build_row() | {"classification_status": "error"}
    conn = FakeConnection([FakeCursor(one=row)])
    repo = AuctionItemRepository(conn)  # type: ignore[arg-type]

    record = repo.update_classification_status(
        item_db_id=1,
        status=ClassificationStatus.ERROR,
        updated_at=datetime(2026, 4, 4, 13, 0, tzinfo=timezone.utc),
        attempted_at=datetime(2026, 4, 4, 13, 0, tzinfo=timezone.utc),
        error_code="classifier_execution_failed",
        error_message="boom",
        error_context={"exception_type": "RuntimeError"},
    )

    assert record.classification_status is ClassificationStatus.ERROR
    query, params = conn.calls[0]
    assert "SET classification_status = %s" in query
    assert params[0] == "error"
    assert params[1] == "classifier_execution_failed"
    assert params[2] == "boom"


def test_update_classification_result_updates_fields_and_status() -> None:
    row = build_row() | {
        "category": "accessory",
        "subcategory": "controller",
        "attributes_json": {"platform": "playstation_2"},
        "classification_error_code": None,
        "classification_error_message": None,
        "classification_error_context": None,
        "classification_attempted_at": datetime(2026, 4, 4, 13, 0, tzinfo=timezone.utc),
        "classification_attempts": 1,
        "classification_status": "classified",
    }
    conn = FakeConnection([FakeCursor(one=row)])
    repo = AuctionItemRepository(conn)  # type: ignore[arg-type]

    record = repo.update_classification_result(
        item_db_id=1,
        category="accessory",
        subcategory="controller",
        attributes_json={"platform": "playstation_2"},
        status=ClassificationStatus.CLASSIFIED,
        updated_at=datetime(2026, 4, 4, 13, 0, tzinfo=timezone.utc),
    )

    assert record.category == "accessory"
    assert record.subcategory == "controller"
    assert record.attributes_json == {"platform": "playstation_2"}
    query, params = conn.calls[0]
    assert "SET category = %s" in query
    assert params[0] == "accessory"
