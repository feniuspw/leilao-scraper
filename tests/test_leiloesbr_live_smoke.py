from __future__ import annotations

import pytest

from app.scrapers.runner import LeiloesBrRunner
from tests.conftest import TEST_CATEGORIA


@pytest.mark.smoke
def test_live_seed_url_returns_items() -> None:
    result = LeiloesBrRunner().run_once(categoria=TEST_CATEGORIA)

    assert result.pages_fetched >= 1
    assert len(result.items) > 0

    sample = result.items[0]
    assert sample.source == "leiloesbr"
    assert sample.url.startswith("https://")
    assert "/peca.asp?Id=" in sample.url
    assert sample.auction_id
    assert sample.item_id
    assert sample.title
    assert sample.auction_time
    assert sample.state
    assert sample.auctioneer_name
