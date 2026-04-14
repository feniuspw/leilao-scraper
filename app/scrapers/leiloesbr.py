from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.repositories.categorias import Categoria
from app.scrapers.normalizers import (
    BASE_URL,
    normalize_detail_url,
    normalize_page_url,
    page_number_from_url,
    parse_bid_count,
    parse_white_label_detail,
    parse_price,
    parse_schedule_info,
)


@dataclass(frozen=True)
class ListingItem:
    source: str
    url: str
    auction_id: str
    item_id: str
    title: str
    price: Decimal
    bid_count: int | None
    auction_date: date
    auction_time: str
    state: str
    auctioneer_name: str
    segmento: str
    categoria_nome: str
    categoria_id: int
    thumb_url: str | None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["price"] = format(self.price, ".2f")
        payload["auction_date"] = self.auction_date.isoformat()
        return payload


@dataclass(frozen=True)
class ParsedListingCard:
    item: ListingItem
    is_new_auction: bool


@dataclass(frozen=True)
class DetailPayload:
    description: str | None
    gallery_urls: list[str]


class LeiloesBrParser:
    card_selector = "div.col-12.col-sm-6.col-md-3.px-2.mostbidded"
    detail_description_selectors = (".lote-desc.text-list", ".lote-desc p")

    def parse_listing_page(self, html: str, *, categoria: Categoria) -> list[ListingItem]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select(self.card_selector)
        return [self.parse_card(card, categoria=categoria).item for card in cards]

    def parse_listing_page_with_flags(self, html: str, *, categoria: Categoria) -> list[ParsedListingCard]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select(self.card_selector)
        return [self.parse_card(card, categoria=categoria) for card in cards]

    def parse_card(self, card: Tag, *, categoria: Categoria) -> ParsedListingCard:
        title_anchor = self._require_one(card, ".mostbidded__title a")
        price_node = self._require_one(card, ".product-price.venda-price")
        detail_link = self._require_one(card, "a.stretched-link")
        info_nodes = card.select(".mostbidded__info")
        if len(info_nodes) < 2:
            raise ValueError("expected two info nodes")

        title = title_anchor.get("title") or title_anchor.get_text(" ", strip=True)
        href = detail_link.get("href")
        if not title or not href:
            raise ValueError("missing title or detail url")

        auction_date, auction_time, state = parse_schedule_info(
            info_nodes[0].get_text(" ", strip=True)
        )
        auctioneer_anchor = info_nodes[1].select_one("a")
        auctioneer_name = (
            auctioneer_anchor.get_text(" ", strip=True)
            if auctioneer_anchor
            else info_nodes[1].get_text(" ", strip=True)
        )
        if not auctioneer_name:
            raise ValueError("missing auctioneer")

        auction_id, item_id, final_item_url = parse_white_label_detail(
            href, base_url=BASE_URL
        )
        bid_node = card.select_one(".bid-text")
        bid_count = parse_bid_count(bid_node.get_text(" ", strip=True)) if bid_node else None
        sale_flash = card.select_one(".sale-flash")
        is_new_auction = False
        if sale_flash is not None:
            is_new_auction = "novo leilão" in sale_flash.get_text(" ", strip=True).lower()
        image_node = card.select_one("img")
        thumb_url = None
        if image_node is not None:
            thumb_url = image_node.get("data-src") or image_node.get("src")
            if thumb_url and thumb_url.startswith("//"):
                thumb_url = f"https:{thumb_url}"

        return ParsedListingCard(
            item=ListingItem(
                source="leiloesbr",
                url=final_item_url,
                auction_id=auction_id,
                item_id=item_id,
                title=title.strip(),
                price=parse_price(price_node.get_text(" ", strip=True)),
                bid_count=bid_count,
                auction_date=auction_date,
                auction_time=auction_time,
                state=state,
                auctioneer_name=auctioneer_name,
                segmento=categoria.segmento,
                categoria_nome=categoria.nome,
                categoria_id=categoria.id,
                thumb_url=thumb_url,
            ),
            is_new_auction=is_new_auction,
        )

    def parse_detail_page(self, html: str) -> DetailPayload:
        soup = BeautifulSoup(html, "html.parser")
        description = None
        for selector in self.detail_description_selectors:
            node = soup.select_one(selector)
            if node is not None:
                text = " ".join(node.get_text(" ", strip=True).split())
                if text:
                    description = text
                    break

        if description is None:
            meta = soup.select_one('meta[property="og:description"]')
            if meta is not None and meta.get("content"):
                description = " ".join(str(meta["content"]).strip().split())

        gallery: list[str] = []
        for image in soup.select("img"):
            src = image.get("data-src") or image.get("src") or ""
            if not src or "cloudfront.net" not in src:
                continue
            normalized = f"https:{src}" if src.startswith("//") else src
            if normalized not in gallery:
                gallery.append(normalized)

        return DetailPayload(description=description, gallery_urls=gallery)

    def extract_pagination_urls(self, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        urls = {
            normalize_page_url(anchor["href"], base_url=BASE_URL)
            for anchor in soup.select(".pagination a.page-link[href]")
        }
        return sorted(urls, key=page_number_from_url)

    @staticmethod
    def _require_one(node: Tag, selector: str) -> Tag:
        match = node.select_one(selector)
        if match is None:
            raise ValueError(f"missing selector: {selector}")
        return match
