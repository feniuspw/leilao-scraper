from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from app.scrapers.leiloesbr import LeiloesBrParser
from app.scrapers.normalizers import (
    build_new_auctions_url,
    build_seed_url,
    compute_content_hash,
    parse_bid_count,
    normalize_detail_url,
    parse_price,
    parse_schedule_info,
    parse_white_label_detail,
)
from tests.conftest import FIXTURES_DIR, TEST_CATEGORIA


def test_url_builders_and_content_hash() -> None:
    assert build_seed_url(TEST_CATEGORIA.tp_hex).startswith("https://leiloesbr.com.br/busca_andamento.asp?")
    assert build_new_auctions_url(TEST_CATEGORIA.tp_hex).startswith("https://leiloesbr.com.br/busca_andamento.asp?")
    assert compute_content_hash(Decimal("290.00"), 3, "SP")


def test_parse_price() -> None:
    assert parse_price("R$ 290,00") == Decimal("290.00")
    assert parse_price("R$ 1.234,56") == Decimal("1234.56")


def test_parse_schedule_info() -> None:
    assert parse_schedule_info("6/4/2026 - 18h - SP") == (date(2026, 4, 6), "18h", "SP")
    assert parse_schedule_info("7/4/2026 - 20h - RJ") == (date(2026, 4, 7), "20h", "RJ")


def test_parse_bid_count() -> None:
    assert parse_bid_count("1 Lance") == 1
    assert parse_bid_count("16 Lances") == 16


def test_normalize_detail_url() -> None:
    assert normalize_detail_url("abre_catalogo.asp?t=1|http://example.com|1|2") == (
        "https://leiloesbr.com.br/abre_catalogo.asp?t=1|http://example.com|1|2"
    )


def test_parse_white_label_detail() -> None:
    auction_id, item_id, final_item_url = parse_white_label_detail(
        "abre_catalogo.asp?t=1|http://www.medievalleiloes.com.br|60142|29887617"
    )

    assert auction_id == "60142"
    assert item_id == "29887617"
    assert final_item_url == "https://www.medievalleiloes.com.br/peca.asp?Id=29887617"


def test_parse_card_prefers_anchor_title() -> None:
    html = """
    <div class="col-12 col-sm-6 col-md-3 px-2 mostbidded mb-3 mb-lg-4">
      <div class="product-image img-box-inner w-100">
        <div class="sale-flash badge bg-purple p-2">Novo leilão</div>
        <p class="bid-text button button-3d button-small"> 3 Lances</p>
      </div>
      <div class="product-desc mostbidded__contentcontainer position-relative">
        <div class="mostbidded__title product-title mb-2">
          <a href="abre_catalogo.asp?t=1|http://example.com|1|2" title="Título completo">
            <h3>Título truncado...</h3>
          </a>
        </div>
        <div class="product-price venda-price font-secondary pt-3 mb-2">R$ 290,00</div>
        <div class="mostbidded__info product-price font-primary text-black-50 mb-0">6/4/2026 - 18h - SP</div>
        <div class="mostbidded__info product-price font-primary text-black-50"><a>Medieval Leilões</a></div>
      </div>
      <a target="_blank" href="abre_catalogo.asp?t=1|http://example.com|1|2" class="stretched-link"></a>
    </div>
    """
    parser = LeiloesBrParser()
    soup = BeautifulSoup(html, "html.parser")

    parsed_card = parser.parse_card(soup.select_one(parser.card_selector), categoria=TEST_CATEGORIA)
    item = parsed_card.item

    assert item.title == "Título completo"
    assert item.source == "leiloesbr"
    assert item.auction_id == "1"
    assert item.item_id == "2"
    assert item.url == "https://example.com/peca.asp?Id=2"
    assert item.price == Decimal("290.00")
    assert item.bid_count == 3
    assert parsed_card.is_new_auction is True
    assert item.auction_date == date(2026, 4, 6)
    assert item.auction_time == "18h"
    assert item.state == "SP"
    assert item.auctioneer_name == "Medieval Leilões"
    assert item.categoria_id == TEST_CATEGORIA.id
    assert item.thumb_url is None


def test_parse_card_requires_expected_fields() -> None:
    parser = LeiloesBrParser()
    soup = BeautifulSoup('<div class="col-12 col-sm-6 col-md-3 px-2 mostbidded"></div>', "html.parser")

    with pytest.raises(ValueError):
        parser.parse_card(soup.select_one(parser.card_selector), categoria=TEST_CATEGORIA)


def test_parse_fixture_page_1_extracts_known_items() -> None:
    parser = LeiloesBrParser()
    html = (FIXTURES_DIR / "leiloesbr_page_1.html").read_text(encoding="utf-8", errors="ignore")

    items = parser.parse_listing_page(html, categoria=TEST_CATEGORIA)

    assert len(items) == 126
    assert items[0].title == (
        "SONY - Playstation 2, funcionando. Sem garantias futuras. "
        "Obs. somente o console, sem os cabos e sem os controles."
    )
    assert items[0].auction_id == "60142"
    assert items[0].item_id == "29887617"
    assert items[0].url == "https://www.medievalleiloes.com.br/peca.asp?Id=29887617"
    assert items[0].price == Decimal("290.00")
    assert items[0].bid_count is None
    assert items[0].auction_date == date(2026, 4, 6)
    assert items[0].auction_time == "18h"
    assert items[0].state == "SP"
    assert items[0].auctioneer_name == "Medieval Leilões"
    assert any("Fotomania" in item.title for item in items)
    assert any("Gradiente Phantom System" in item.title for item in items)


def test_extract_pagination_urls_from_fixture_page_1() -> None:
    parser = LeiloesBrParser()
    html = (FIXTURES_DIR / "leiloesbr_page_1.html").read_text(encoding="utf-8", errors="ignore")

    urls = parser.extract_pagination_urls(html)

    assert len(urls) == 4
    assert urls[0].startswith("https://leiloesbr.com.br/busca_andamento.asp?")
    assert any("pag=2" in url for url in urls)
    assert any("pag=9" in url for url in urls)


def test_parse_fixture_new_auctions_page_extracts_flags() -> None:
    parser = LeiloesBrParser()
    html = (FIXTURES_DIR / "leiloesbr_new_page_1.html").read_text(encoding="utf-8", errors="ignore")

    cards = parser.parse_listing_page_with_flags(html, categoria=TEST_CATEGORIA)

    assert len(cards) > 0
    assert cards[0].is_new_auction is True
    assert cards[0].item.bid_count is None
    assert any(card.item.bid_count == 1 for card in cards if card.item.bid_count is not None)


def test_parse_detail_page_prefers_detail_node() -> None:
    parser = LeiloesBrParser()
    html = (FIXTURES_DIR / "leiloesbr_item_detail.html").read_text(encoding="utf-8")

    payload = parser.parse_detail_page(html)

    assert payload.description == (
        "SONY - Playstation 2, funcionando. Sem garantias futuras. "
        "Obs. somente o console, sem os cabos e sem os controles."
    )
    assert payload.gallery_urls == []
