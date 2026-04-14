from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from random import uniform
from time import sleep

from app.config import get_settings
from app.observability import get_logger
from app.repositories.categorias import Categoria
from app.scrapers.client import ScraperClient
from app.scrapers.leiloesbr import LeiloesBrParser, ListingItem
from app.scrapers.normalizers import (
    build_new_auctions_url,
    build_seed_url,
    normalize_page_url,
    page_number_from_url,
)


@dataclass(frozen=True)
class ScrapeRunResult:
    started_at: datetime
    finished_at: datetime
    pages_fetched: int
    items: list[ListingItem]


class LeiloesBrRunner:
    def __init__(
        self,
        *,
        client: ScraperClient | None = None,
        parser: LeiloesBrParser | None = None,
    ) -> None:
        self.client = client or ScraperClient()
        self.parser = parser or LeiloesBrParser()
        self.empty_page_retries = 3
        self.settings = get_settings()
        self.default_front_pages = self.settings.scraper_default_max_pages
        self.logger = get_logger("scraper_runner")

    def run_once(
        self,
        *,
        categoria: Categoria,
        max_pages: int | None = None,
        full_scan: bool = False,
    ) -> ScrapeRunResult:
        started_at = datetime.now(timezone.utc)
        seed_url = build_seed_url(categoria.tp_hex)
        normalized_seed = normalize_page_url(seed_url)
        if full_scan:
            pages_fetched, items = self._collect_full_scan(normalized_seed, categoria=categoria)
        else:
            first_fetch, first_page_items = self._fetch_and_parse_with_retry(normalized_seed, categoria=categoria)
            page_urls = [normalized_seed]
            page_urls.extend(self.parser.extract_pagination_urls(first_fetch.html))
            selected_urls = page_urls[: (max_pages or self.default_front_pages)]

            items = []
            seen_urls: set[str] = set()
            for index, page_url in enumerate(selected_urls):
                if index == 0:
                    page_items = first_page_items
                else:
                    _, page_items = self._fetch_and_parse_with_retry(page_url, categoria=categoria)
                    self._sleep_between_pages()
                for item in page_items:
                    if item.url in seen_urls:
                        continue
                    seen_urls.add(item.url)
                    items.append(item)
            pages_fetched = len(selected_urls)

        finished_at = datetime.now(timezone.utc)
        return ScrapeRunResult(
            started_at=started_at,
            finished_at=finished_at,
            pages_fetched=pages_fetched,
            items=items,
        )

    def run_new_auctions_scan(
        self,
        *,
        categoria: Categoria,
    ) -> ScrapeRunResult:
        started_at = datetime.now(timezone.utc)
        seed_url = build_new_auctions_url(categoria.tp_hex)
        normalized_seed = normalize_page_url(seed_url)
        visited_pages: set[str] = set()
        pending_urls = [normalized_seed]
        items: list[ListingItem] = []
        seen_urls: set[str] = set()
        stop_scan = False

        while pending_urls and not stop_scan:
            current_url = pending_urls.pop(0)
            if current_url in visited_pages:
                continue

            fetch, page_items = self._fetch_and_parse_new_auctions_with_retry(current_url, categoria=categoria)
            visited_pages.add(current_url)

            for parsed_card in page_items:
                if not parsed_card.is_new_auction:
                    stop_scan = True
                    break
                if parsed_card.item.url in seen_urls:
                    continue
                seen_urls.add(parsed_card.item.url)
                items.append(parsed_card.item)

            if stop_scan:
                break

            for discovered_url in self.parser.extract_pagination_urls(fetch.html):
                if discovered_url not in visited_pages and discovered_url not in pending_urls:
                    pending_urls.append(discovered_url)

            pending_urls.sort(key=page_number_from_url)
            if pending_urls:
                self._sleep_between_pages()

        finished_at = datetime.now(timezone.utc)
        return ScrapeRunResult(
            started_at=started_at,
            finished_at=finished_at,
            pages_fetched=len(visited_pages),
            items=items,
        )

    def _fetch_and_parse_with_retry(self, url: str, *, categoria: Categoria) -> tuple[object, list[ListingItem]]:
        last_fetch = None
        last_items: list[ListingItem] = []
        for _ in range(self.empty_page_retries):
            fetch = self.client.fetch_text(url)
            items = self.parser.parse_listing_page(fetch.html, categoria=categoria)
            last_fetch = fetch
            last_items = items
            if items:
                return fetch, items
        if last_fetch is None:
            raise RuntimeError(f"failed to fetch {url}")
        return last_fetch, last_items

    def _collect_full_scan(self, seed_url: str, *, categoria: Categoria) -> tuple[int, list[ListingItem]]:
        pending_urls = [seed_url]
        visited_pages: set[str] = set()
        seen_urls: set[str] = set()
        items: list[ListingItem] = []

        while pending_urls:
            current_url = pending_urls.pop(0)
            if current_url in visited_pages:
                continue
            fetch, page_items = self._fetch_and_parse_with_retry(current_url, categoria=categoria)
            visited_pages.add(current_url)

            for item in page_items:
                if item.url in seen_urls:
                    continue
                seen_urls.add(item.url)
                items.append(item)

            for discovered_url in self.parser.extract_pagination_urls(fetch.html):
                if discovered_url not in visited_pages and discovered_url not in pending_urls:
                    pending_urls.append(discovered_url)

            pending_urls.sort(key=page_number_from_url)
            if pending_urls:
                self._sleep_between_pages()

        return len(visited_pages), items

    def _fetch_and_parse_new_auctions_with_retry(self, url: str, *, categoria: Categoria) -> tuple[object, list[object]]:
        last_fetch = None
        last_items: list[object] = []
        for _ in range(self.empty_page_retries):
            fetch = self.client.fetch_text(url)
            items = self.parser.parse_listing_page_with_flags(fetch.html, categoria=categoria)
            last_fetch = fetch
            last_items = items
            if items:
                return fetch, items
        if last_fetch is None:
            raise RuntimeError(f"failed to fetch {url}")
        return last_fetch, last_items

    def _sleep_between_pages(self) -> None:
        sleep(uniform(self.settings.scraper_page_delay_min, self.settings.scraper_page_delay_max))
