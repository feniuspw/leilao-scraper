from __future__ import annotations

from dataclasses import dataclass
import random
import time
from typing import Final
from urllib.parse import urlparse

import httpx

from app.config import get_settings
from app.observability import get_logger


DEFAULT_TIMEOUT: Final[float] = 20.0
DEFAULT_RETRIES: Final[int] = 3
DEFAULT_USER_AGENT: Final[str] = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS: Final[dict[str, str]] = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "accept-language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "cache-control": "no-cache",
    "pragma": "no-cache",
}


@dataclass(frozen=True)
class FetchResult:
    url: str
    html: str


class ScraperClient:
    def __init__(
        self,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        user_agent: str = DEFAULT_USER_AGENT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self.timeout = timeout if timeout != DEFAULT_TIMEOUT else settings.scraper_detail_timeout
        self.max_retries = retries if retries != DEFAULT_RETRIES else settings.scraper_http_max_retries
        self.user_agent = user_agent
        self.transport = transport
        self.circuit_window_seconds = settings.scraper_circuit_window_seconds
        self.circuit_max_errors = settings.scraper_circuit_max_errors
        self.circuit_cooldown_seconds = settings.scraper_circuit_cooldown_seconds
        self._host_failures: dict[str, list[float]] = {}
        self._host_cooldowns: dict[str, float] = {}
        self.logger = get_logger("scraper_client")

    def fetch_text(self, url: str) -> FetchResult:
        headers = {"user-agent": self.user_agent}
        last_error: Exception | None = None
        host = self._host_from_url(url)
        self._raise_if_circuit_open(host)
        with httpx.Client(
            follow_redirects=True,
            timeout=self.timeout,
            headers={**DEFAULT_HEADERS, **headers},
            transport=self.transport,
        ) as client:
            for attempt in range(1, self.max_retries + 1):
                started_at = time.monotonic()
                try:
                    response = client.get(url)
                    duration_ms = int((time.monotonic() - started_at) * 1000)
                    self.logger.info(
                        "http_fetch",
                        "http request completed",
                        url=url,
                        status=response.status_code,
                        duration_ms=duration_ms,
                        attempt=attempt,
                    )
                    if response.status_code in (429, 503):
                        retry_after = int(response.headers.get("Retry-After", "0") or 0)
                        time.sleep(max(retry_after, self._backoff_seconds(attempt)))
                        continue
                    response.raise_for_status()
                    self._reset_host_failures(host)
                    return FetchResult(url=str(response.url), html=response.text)
                except httpx.TimeoutException as exc:
                    last_error = exc
                    duration_ms = int((time.monotonic() - started_at) * 1000)
                    circuit_opened = self._record_host_failure(host)
                    self.logger.warning(
                        "http_fetch_error",
                        "http request failed",
                        url=url,
                        error=str(exc),
                        duration_ms=duration_ms,
                        attempt=attempt,
                        host=host,
                        circuit_opened=circuit_opened,
                    )
                    timeout_retry_limit = min(self.max_retries, 2)
                    if attempt < timeout_retry_limit and not circuit_opened:
                        time.sleep(self._timeout_backoff_seconds(attempt))
                        continue
                    break
                except httpx.HTTPError as exc:
                    last_error = exc
                    duration_ms = int((time.monotonic() - started_at) * 1000)
                    self.logger.warning(
                        "http_fetch_error",
                        "http request failed",
                        url=url,
                        error=str(exc),
                        duration_ms=duration_ms,
                        attempt=attempt,
                        host=host,
                    )
                    if attempt < self.max_retries:
                        time.sleep(self._backoff_seconds(attempt))
        raise RuntimeError(f"failed to fetch {url}") from last_error

    def _raise_if_circuit_open(self, host: str) -> None:
        if not host:
            return
        cooldown_until = self._host_cooldowns.get(host)
        now = time.monotonic()
        if cooldown_until is None or cooldown_until <= now:
            if cooldown_until is not None:
                self._host_cooldowns.pop(host, None)
                self._host_failures.pop(host, None)
            return
        remaining_seconds = int(cooldown_until - now)
        self.logger.warning(
            "http_circuit_open",
            "host circuit open, skipping request",
            host=host,
            cooldown_remaining_seconds=remaining_seconds,
        )
        raise RuntimeError(f"host circuit open for {host}")

    def _record_host_failure(self, host: str) -> bool:
        if not host:
            return False
        now = time.monotonic()
        window_start = now - self.circuit_window_seconds
        failures = [timestamp for timestamp in self._host_failures.get(host, []) if timestamp >= window_start]
        failures.append(now)
        self._host_failures[host] = failures
        if len(failures) < self.circuit_max_errors:
            return False
        cooldown_until = now + self.circuit_cooldown_seconds
        self._host_cooldowns[host] = cooldown_until
        self.logger.warning(
            "http_circuit_trip",
            "host circuit tripped after repeated failures",
            host=host,
            failure_count=len(failures),
            cooldown_seconds=self.circuit_cooldown_seconds,
        )
        return True

    def _reset_host_failures(self, host: str) -> None:
        if not host:
            return
        self._host_failures.pop(host, None)
        self._host_cooldowns.pop(host, None)

    @staticmethod
    def _host_from_url(url: str) -> str:
        return urlparse(url).netloc.lower()

    @staticmethod
    def _backoff_seconds(attempt: int) -> float:
        base = min(5 * (3 ** (attempt - 1)), 45)
        return base + random.uniform(0, base * 0.3)

    @staticmethod
    def _timeout_backoff_seconds(attempt: int) -> float:
        base = min(float(attempt), 3.0)
        return base + random.uniform(0, 0.5)
