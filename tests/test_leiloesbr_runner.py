from __future__ import annotations

from bs4 import BeautifulSoup

from app.scrapers.client import FetchResult
from app.scrapers.normalizers import normalize_page_url
from app.scrapers.runner import LeiloesBrRunner
from tests.conftest import FIXTURES_DIR, TEST_CATEGORIA, TEST_NEW_AUCTIONS_URL, TEST_SEED_URL


class FakeClient:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch_text(self, url: str) -> FetchResult:
        self.calls.append(url)
        return FetchResult(url=url, html=self.pages[url])


def load_fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8", errors="ignore")


def build_page(card_html_blocks: list[str], pagination_links: list[str]) -> str:
    pagination = "".join(
        f'<a class="page-link" href="{href}">{index}</a>'
        for index, href in enumerate(pagination_links, start=1)
    )
    cards = "\n".join(card_html_blocks)
    return (
        "<html><body>"
        f'<div class="pagination">{pagination}</div>'
        f'<div class="row">{cards}</div>'
        "</body></html>"
    )


def first_card_from_fixture(name: str) -> str:
    soup = BeautifulSoup(load_fixture(name), "html.parser")
    card = soup.select_one("div.col-12.col-sm-6.col-md-3.px-2.mostbidded")
    assert card is not None
    return str(card)


def test_runner_aggregates_paginated_pages_without_duplicates() -> None:
    page_1 = build_page(
        [first_card_from_fixture("leiloesbr_page_1.html")],
        ["busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2"],
    )
    page_2 = build_page(
        [first_card_from_fixture("leiloesbr_page_2.html")],
        [],
    )
    pages = {
        normalize_page_url(TEST_SEED_URL): page_1,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2"
        ): page_2,
    }
    runner = LeiloesBrRunner(client=FakeClient(pages))

    result = runner.run_once(categoria=TEST_CATEGORIA, full_scan=True)

    assert result.pages_fetched == 2
    assert len(result.items) == 2
    assert any("Playstation 2" in item.title for item in result.items)
    assert any("ROCKMAN 3" in item.title for item in result.items)


def test_runner_fetches_up_to_requested_number_of_pages(monkeypatch) -> None:
    page_1 = build_page(
        [first_card_from_fixture("leiloesbr_page_1.html")],
        [
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=3",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=4",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=9",
        ],
    )
    empty_page = build_page([], [])
    pages = {
        normalize_page_url(TEST_SEED_URL): page_1,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2"
        ): empty_page,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=3"
        ): empty_page,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=4"
        ): empty_page,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=9"
        ): empty_page,
    }
    runner = LeiloesBrRunner(client=FakeClient(pages))
    monkeypatch.setattr("app.scrapers.runner.sleep", lambda _: None)
    result = runner.run_once(categoria=TEST_CATEGORIA, max_pages=4)
    assert result.pages_fetched == 4


def test_runner_default_scan_limits_page_count() -> None:
    page_1 = build_page(
        [first_card_from_fixture("leiloesbr_page_1.html")],
        [
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=3",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=4",
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=5",
        ],
    )
    page_2 = build_page([first_card_from_fixture("leiloesbr_page_2.html")], [])
    pages = {
        normalize_page_url(TEST_SEED_URL): page_1,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=2"
        ): page_2,
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=3"
        ): build_page([], []),
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=4"
        ): build_page([], []),
        normalize_page_url(
            "busca_andamento.asp?pesquisa=&op=2&v=126&tp=|566964656F2047616D6573|&b=0&pag=5"
        ): build_page([], []),
    }
    runner = LeiloesBrRunner(client=FakeClient(pages))

    result = runner.run_once(categoria=TEST_CATEGORIA, max_pages=4)

    assert result.pages_fetched == 4


def test_runner_new_auctions_scan_stops_at_first_non_new_item() -> None:
    new_html = load_fixture("leiloesbr_new_page_1.html")
    soup = BeautifulSoup(new_html, "html.parser")
    cards = soup.select("div.col-12.col-sm-6.col-md-3.px-2.mostbidded")
    assert len(cards) >= 2
    first_card = str(cards[0])
    second_card = str(cards[1]).replace("Novo leilão", "Leilão atual")
    page_1 = build_page(
        [first_card, second_card],
        ["busca_andamento.asp?op=9&pesquisa=&ga=*&uf=*&v=126&b=0&tp=|566964656F2047616D6573|&pag=2"],
    )
    page_2 = build_page([first_card], [])
    pages = {
        normalize_page_url(TEST_NEW_AUCTIONS_URL): page_1,
        normalize_page_url(
            "busca_andamento.asp?op=9&pesquisa=&ga=*&uf=*&v=126&b=0&tp=|566964656F2047616D6573|&pag=2"
        ): page_2,
    }
    runner = LeiloesBrRunner(client=FakeClient(pages))

    result = runner.run_new_auctions_scan(categoria=TEST_CATEGORIA)

    assert result.pages_fetched == 1
    assert len(result.items) == 1
    assert "Novo" not in result.items[0].title
