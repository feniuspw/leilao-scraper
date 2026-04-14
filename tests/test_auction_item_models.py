from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from app.entities import (
    AuctionItemRecord,
    AuctionItemUpsert,
    ClassificationResult,
    DiscoveredItemMessage,
    ClassificationQueueMessage,
    ClassificationStatus,
    PersistItemMessage,
)
from app.scrapers.normalizers import compute_content_hash
from tests.conftest import TEST_CATEGORIA


def test_auction_item_upsert_defaults_classification_status_to_pending() -> None:
    item = AuctionItemUpsert(
        source="leiloesbr",
        auction_id="60142",
        item_id="29887617",
        url="https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
        title="PS2",
        description=None,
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
        observed_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
    )

    assert item.classification_status is ClassificationStatus.PENDING
    assert item.category is None
    assert item.subcategory is None
    assert item.attributes_json is None


def test_classification_queue_message_contains_only_database_id() -> None:
    message = ClassificationQueueMessage(item_db_id=123)

    assert message.model_dump() == {"item_db_id": 123}


def test_auction_item_record_parses_classification_status() -> None:
    record = AuctionItemRecord.model_validate(
        {
            "id": 1,
            "source": "leiloesbr",
            "auction_id": "60142",
            "item_id": "29887617",
            "url": "https://www.medievalleiloes.com.br/peca.asp?Id=29887617",
            "title": "PS2",
            "description": "Console",
            "price": "290.00",
            "bid_count": 1,
            "auction_date": "2026-04-06",
            "auction_time": "18h",
            "state": "SP",
            "auctioneer_name": "Medieval Leilões",
            "categoria_id": TEST_CATEGORIA.id,
            "thumb_url": "https://cdn.example/thumb.jpg",
            "gallery_urls": ["https://cdn.example/gallery.jpg"],
            "content_hash": "abc123",
            "created_at": "2026-04-04T12:00:00+00:00",
            "updated_at": "2026-04-04T12:00:00+00:00",
            "last_seen_at": "2026-04-04T12:00:00+00:00",
            "category": "game",
            "subcategory": "single_game",
            "attributes_json": {"platform": "playstation_2"},
            "classification_error_code": None,
            "classification_error_message": None,
            "classification_error_context": None,
            "classification_attempted_at": None,
            "classification_attempts": 0,
            "classification_status": "classified",
        }
    )

    assert record.classification_status is ClassificationStatus.CLASSIFIED
    assert record.category == "game"
    assert record.subcategory == "single_game"
    assert record.attributes_json == {"platform": "playstation_2"}
    assert record.classification_attempts == 0


def test_discovered_message_converts_to_upsert() -> None:
    message = DiscoveredItemMessage(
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

    item = message.to_upsert(description="Console", gallery_urls=["https://cdn.example/gallery.jpg"], content_hash="abc123")

    assert item.description == "Console"
    assert item.classification_status is ClassificationStatus.PENDING
    assert item.categoria_id == TEST_CATEGORIA.id
    assert item.gallery_urls == ["https://cdn.example/gallery.jpg"]


def test_persist_message_includes_description() -> None:
    message = PersistItemMessage(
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
        segmento=TEST_CATEGORIA.segmento,
        categoria_nome=TEST_CATEGORIA.nome,
        categoria_id=TEST_CATEGORIA.id,
        thumb_url="https://cdn.example/thumb.jpg",
        observed_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
    )

    assert message.description == "Console"


def test_classification_result_accepts_generic_attributes_json() -> None:
    result = ClassificationResult(
        status="classified",
        category="accessory",
        subcategory="controller",
        attributes_json={
            "platform": "playstation_2",
            "media_format": None,
            "bundle_scope": None,
        },
        reason="controle identificado",
    )

    assert result.attributes_json["platform"] == "playstation_2"


def test_classification_result_supports_error_payload() -> None:
    result = ClassificationResult(
        status="error",
        category=None,
        subcategory=None,
        attributes_json={},
        error_code="non_gaming_item",
        reason="item fora do domínio",
    )

    assert result.status == "error"
    assert result.error_code == "non_gaming_item"
