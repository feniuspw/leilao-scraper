from __future__ import annotations

import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal

from app.cli import main
from app.scrapers.leiloesbr import ListingItem
from app.scrapers.runner import ScrapeRunResult
from tests.conftest import TEST_CATEGORIA


class FakeRunner:
    def run_once(
        self,
        *,
        categoria,
        max_pages: int | None = None,
        full_scan: bool = False,
    ) -> ScrapeRunResult:
        assert categoria.slug == TEST_CATEGORIA.slug
        return ScrapeRunResult(
            started_at=datetime(2026, 4, 4, 12, 0, tzinfo=timezone.utc),
            finished_at=datetime(2026, 4, 4, 12, 0, 1, tzinfo=timezone.utc),
            pages_fetched=9 if full_scan else (max_pages or 2),
            items=[
                ListingItem(
                    source="leiloesbr",
                    url="https://www.medievalleiloes.com.br/peca.asp?Id=2",
                    auction_id="60142",
                    item_id="2",
                    title="SONY - Playstation 2",
                    price=Decimal("290.00"),
                    bid_count=3,
                    auction_date=date(2026, 4, 6),
                    auction_time="18h",
                    state="SP",
                    auctioneer_name="Medieval Leilões",
                    segmento=TEST_CATEGORIA.segmento,
                    categoria_nome=TEST_CATEGORIA.nome,
                    categoria_id=TEST_CATEGORIA.id,
                    thumb_url="https://cdn.example/thumb.jpg",
                )
            ],
        )

    def run_new_auctions_scan(self, *, categoria) -> ScrapeRunResult:
        return self.run_once(categoria=categoria)


class FakePipeline:
    def publish_front_pages(self, *, categoria, max_pages: int, full_scan: bool) -> ScrapeRunResult:
        assert categoria.slug == TEST_CATEGORIA.slug
        assert max_pages == 4
        assert full_scan is False
        return FakeRunner().run_once(categoria=categoria, max_pages=max_pages)

    def publish_new_auctions(self, *, categoria) -> ScrapeRunResult:
        assert categoria.slug == TEST_CATEGORIA.slug
        return FakeRunner().run_once(categoria=categoria, max_pages=1)

    def publish_front_pages_all(self, *, max_pages: int, full_scan: bool) -> list[ScrapeRunResult]:
        return [FakeRunner().run_once(categoria=TEST_CATEGORIA, max_pages=max_pages, full_scan=full_scan)]

    def publish_new_auctions_all(self) -> list[ScrapeRunResult]:
        return [FakeRunner().run_once(categoria=TEST_CATEGORIA, max_pages=1)]


class FakeWorker:
    def __init__(self, processed: int = 2) -> None:
        self.processed = processed

    def run_once(self, *, limit: int | None = None) -> int:
        assert limit == 5
        return self.processed


class FakeDatabase:
    def apply_schema(self, schema_path: str) -> None:
        assert schema_path == "schema.sql"

    def connection(self):
        class DummyConn:
            def __enter__(self_inner):
                return self_inner
            def __exit__(self_inner, exc_type, exc, tb):
                return False
            def commit(self_inner):
                return None
        return DummyConn()


def test_queue_front_pages_cli_prints_summary(monkeypatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr("app.cli.DiscoveryPipeline", lambda: FakePipeline())
    monkeypatch.setattr("app.cli._get_categoria_by_slug", lambda database, slug: TEST_CATEGORIA)
    monkeypatch.setattr(
        "app.cli.RabbitMQClient",
        lambda: type("FakeQueueClient", (), {"queues": {"discovered": type("Q", (), {"name": "auction.items.discovered"})()}})(),
    )

    exit_code = main(["queue-front-pages", "--slug", TEST_CATEGORIA.slug, "--max-pages", "4"], stdout=buffer)

    payload = json.loads(buffer.getvalue())
    assert exit_code == 0
    assert payload["published_items"] == 1
    assert payload["queue"] == "auction.items.discovered"


def test_queue_front_pages_all_cli_prints_summary(monkeypatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr("app.cli.DiscoveryPipeline", lambda: FakePipeline())
    monkeypatch.setattr(
        "app.cli.RabbitMQClient",
        lambda: type("FakeQueueClient", (), {"queues": {"discovered": type("Q", (), {"name": "auction.items.discovered"})()}})(),
    )

    exit_code = main(["queue-front-pages", "--all", "--max-pages", "4"], stdout=buffer)

    payload = json.loads(buffer.getvalue())
    assert exit_code == 0
    assert payload["processed_categorias"] == 1


def test_detail_worker_cli_prints_processed_count(monkeypatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr("app.cli.DetailWorker", lambda: FakeWorker(processed=3))

    exit_code = main(["detail-worker", "--limit", "5"], stdout=buffer)

    payload = json.loads(buffer.getvalue())
    assert exit_code == 0
    assert payload["processed_messages"] == 3


def test_init_db_cli_applies_schema(monkeypatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr("app.cli.PostgresDatabase", lambda: FakeDatabase())

    exit_code = main(["init-db", "--schema", "schema.sql"], stdout=buffer)

    payload = json.loads(buffer.getvalue())
    assert exit_code == 0
    assert payload["schema_applied"] == "schema.sql"


def test_health_snapshot_cli_prints_payload(monkeypatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr(
        "app.cli.HealthSnapshotService",
        lambda: type("HS", (), {"snapshot": lambda self: (200, {"status": "ok"})})(),
    )

    exit_code = main(["health-snapshot"], stdout=buffer)

    payload = json.loads(buffer.getvalue())
    assert exit_code == 0
    assert payload["http_status"] == 200
    assert payload["status"] == "ok"
