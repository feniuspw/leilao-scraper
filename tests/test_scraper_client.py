from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.scrapers.client import ScraperClient


def test_scraper_client_uses_configured_timeout(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.scrapers.client.get_settings",
        lambda: SimpleNamespace(
            scraper_detail_timeout=7.0,
            scraper_http_max_retries=4,
            scraper_circuit_window_seconds=60,
            scraper_circuit_max_errors=3,
            scraper_circuit_cooldown_seconds=300,
        ),
    )

    client = ScraperClient()

    assert client.timeout == 7.0


def test_scraper_client_opens_circuit_after_repeated_timeouts(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.scrapers.client.get_settings",
        lambda: SimpleNamespace(
            scraper_detail_timeout=1.0,
            scraper_http_max_retries=4,
            scraper_circuit_window_seconds=60,
            scraper_circuit_max_errors=2,
            scraper_circuit_cooldown_seconds=300,
        ),
    )
    monkeypatch.setattr("app.scrapers.client.time.sleep", lambda _: None)

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise httpx.ReadTimeout("The read operation timed out", request=request)

    client = ScraperClient(transport=httpx.MockTransport(handler), retries=1)
    url = "https://www.abreucolecionismo.com.br/peca.asp?Id=29859597"

    with pytest.raises(RuntimeError, match="failed to fetch"):
        client.fetch_text(url)
    with pytest.raises(RuntimeError, match="failed to fetch"):
        client.fetch_text(url)
    with pytest.raises(RuntimeError, match="host circuit open"):
        client.fetch_text(url)

    assert len(calls) == 2
