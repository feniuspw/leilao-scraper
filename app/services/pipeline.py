from __future__ import annotations

from datetime import datetime, timezone
import random
import time

from app.db import PostgresDatabase
from app.entities import DiscoveredItemMessage
from app.observability import HeartbeatService, get_logger
from app.queue.rabbitmq import RabbitMQClient
from app.repositories.categorias import Categoria, CategoriasRepository
from app.scrapers.runner import LeiloesBrRunner, ScrapeRunResult


class DiscoveryPipeline:
    def __init__(
        self,
        *,
        runner: LeiloesBrRunner | None = None,
        queue: RabbitMQClient | None = None,
        database: PostgresDatabase | None = None,
    ) -> None:
        self.runner = runner or LeiloesBrRunner()
        self.queue = queue or RabbitMQClient()
        self.database = database or PostgresDatabase()
        self.logger = get_logger("discovery_pipeline")

    def publish_front_pages(
        self,
        *,
        categoria: Categoria,
        max_pages: int,
        full_scan: bool,
    ) -> ScrapeRunResult:
        started_at = datetime.now(timezone.utc)
        self.logger.info(
            "categoria_start",
            "starting front-pages discovery",
            categoria_slug=categoria.slug,
            segmento=categoria.segmento,
            tp_hex=categoria.tp_hex,
            max_pages=max_pages,
            full_scan=full_scan,
        )
        result = self.runner.run_once(categoria=categoria, max_pages=max_pages, full_scan=full_scan)
        self._publish_items(result)
        self._mark_success(
            service_name="pipeline.discovery.front_pages",
            metadata={
                "pages_fetched": result.pages_fetched,
                "published_items": len(result.items),
                "duration_ms": int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000),
            },
        )
        self.logger.info(
            "categoria_done",
            "front-pages discovery finished",
            categoria_slug=categoria.slug,
            segmento=categoria.segmento,
            pages_fetched=result.pages_fetched,
            published_items=len(result.items),
        )
        return result

    def publish_new_auctions(self, *, categoria: Categoria) -> ScrapeRunResult:
        started_at = datetime.now(timezone.utc)
        self.logger.info(
            "categoria_start",
            "starting new-auctions discovery",
            categoria_slug=categoria.slug,
            segmento=categoria.segmento,
            tp_hex=categoria.tp_hex,
        )
        result = self.runner.run_new_auctions_scan(categoria=categoria)
        self._publish_items(result)
        self._mark_success(
            service_name="pipeline.discovery.new_auctions",
            metadata={
                "pages_fetched": result.pages_fetched,
                "published_items": len(result.items),
                "duration_ms": int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000),
            },
        )
        self.logger.info(
            "categoria_done",
            "new-auctions discovery finished",
            categoria_slug=categoria.slug,
            segmento=categoria.segmento,
            pages_fetched=result.pages_fetched,
            published_items=len(result.items),
        )
        return result

    def publish_front_pages_all(self, *, max_pages: int, full_scan: bool = False) -> list[ScrapeRunResult]:
        return self._publish_all(mode="front_pages", max_pages=max_pages, full_scan=full_scan)

    def publish_new_auctions_all(self) -> list[ScrapeRunResult]:
        return self._publish_all(mode="new_auctions")

    def _publish_items(self, result: ScrapeRunResult) -> None:
        observed_at = datetime.now(timezone.utc)
        for item in result.items:
            self.queue.publish(
                self.queue.queues["discovered"].name,
                DiscoveredItemMessage(
                    source=item.source,
                    auction_id=item.auction_id,
                    item_id=item.item_id,
                    url=item.url,
                    title=item.title,
                    price=item.price,
                    bid_count=item.bid_count,
                    auction_date=item.auction_date,
                    auction_time=item.auction_time,
                    state=item.state,
                    auctioneer_name=item.auctioneer_name,
                    segmento=item.segmento,
                    categoria_nome=item.categoria_nome,
                    categoria_id=item.categoria_id,
                    thumb_url=item.thumb_url,
                    observed_at=observed_at,
                ),
            )
            self.logger.info(
                "discovery_publish_item",
                "published discovered item",
                queue=self.queue.queues["discovered"].name,
                auction_id=item.auction_id,
                item_id=item.item_id,
            )

    def _publish_all(
        self,
        *,
        mode: str,
        max_pages: int | None = None,
        full_scan: bool = False,
    ) -> list[ScrapeRunResult]:
        started_at = time.monotonic()
        with self.database.connection() as conn:
            categorias = CategoriasRepository(conn).list_enabled()
        self.logger.info("flow_start", "discovery flow started", flow=mode, total_categorias=len(categorias))
        results: list[ScrapeRunResult] = []
        total_pages = 0
        total_items = 0
        for index, categoria in enumerate(categorias, start=1):
            categoria_started = time.monotonic()
            try:
                if mode == "front_pages":
                    result = self.publish_front_pages(categoria=categoria, max_pages=max_pages or 4, full_scan=full_scan)
                else:
                    result = self.publish_new_auctions(categoria=categoria)
                with self.database.connection() as conn:
                    CategoriasRepository(conn).mark_seen(categoria.id)
                    conn.commit()
                results.append(result)
                total_pages += result.pages_fetched
                total_items += len(result.items)
                self.logger.info(
                    "categoria_done",
                    "categoria processed",
                    categoria_slug=categoria.slug,
                    segmento=categoria.segmento,
                    items_found=len(result.items),
                    pages_fetched=result.pages_fetched,
                    duration_ms=int((time.monotonic() - categoria_started) * 1000),
                    position=f"{index}/{len(categorias)}",
                )
            except Exception as exc:
                self.logger.error("categoria_failed", "categoria failed", categoria_slug=categoria.slug, error=str(exc))
            if index < len(categorias):
                time.sleep(random.uniform(self.runner.settings.scraper_categoria_delay_min, self.runner.settings.scraper_categoria_delay_max))
        self.logger.info(
            "flow_end",
            "discovery flow finished",
            flow=mode,
            duration_ms=int((time.monotonic() - started_at) * 1000),
            total_items=total_items,
            total_pages=total_pages,
        )
        return results

    def _mark_success(self, *, service_name: str, metadata: dict[str, object]) -> None:
        with self.database.connection() as conn:
            HeartbeatService(conn).mark_success(
                service_name=service_name,
                component_type="pipeline",
                metadata=metadata,
            )
            conn.commit()
