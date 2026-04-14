from __future__ import annotations

import time
from threading import Lock
from typing import Callable

from app.classification.gemini_classifier import GeminiRateLimitError
from app.entities import ClassificationBatchInput, ClassificationResult


class FallbackClassifier:
    def __init__(
        self,
        *,
        primary: Callable[[str, str | None], ClassificationResult],
        fallback: Callable[[str, str | None], ClassificationResult],
        primary_name: str = "primary",
        fallback_name: str = "fallback",
        min_interval_seconds: float = 20.0,
        primary_rate_limit_cooldown_count: int = 20,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.primary_name = primary_name
        self.fallback_name = fallback_name
        self.min_interval_seconds = min_interval_seconds
        self.primary_rate_limit_cooldown_count = primary_rate_limit_cooldown_count
        self._lock = Lock()
        self._last_call_monotonic: float | None = None
        self._primary_cooldown_remaining = 0
        self.last_backend_used: str | None = None

    def classify(self, title: str, description: str | None = None) -> ClassificationResult:
        if self._should_skip_primary():
            return self._classify_with_fallback(title, description)
        try:
            self._wait_if_needed()
            result = self.primary(title, description)
            self.last_backend_used = self.primary_name
            return result
        except Exception as primary_exc:
            if self._is_primary_rate_limited(primary_exc):
                self._set_primary_cooldown()
            try:
                return self._classify_with_fallback(title, description)
            except Exception as fallback_exc:
                self.last_backend_used = f"{self.primary_name}_then_{self.fallback_name}_failed"
                raise RuntimeError(
                    f"primary classifier failed: {primary_exc}; fallback classifier failed: {fallback_exc}"
                ) from fallback_exc

    def classify_many(self, items: list[ClassificationBatchInput]) -> list[ClassificationResult]:
        if not items:
            return []
        if self._should_skip_primary():
            return self._classify_many_with_fallback(items)

        results: list[ClassificationResult] = []
        for index, item in enumerate(items):
            try:
                self._wait_if_needed()
                result = self.primary(item.title, item.description)
                self.last_backend_used = self.primary_name
                results.append(result)
            except Exception as primary_exc:
                if self._is_primary_rate_limited(primary_exc):
                    self._set_primary_cooldown()
                remaining_items = items[index:]
                try:
                    fallback_results = self._classify_many_with_fallback(remaining_items)
                    return results + fallback_results
                except Exception as fallback_exc:
                    self.last_backend_used = f"{self.primary_name}_then_{self.fallback_name}_failed"
                    raise RuntimeError(
                        f"primary classifier failed: {primary_exc}; fallback classifier failed: {fallback_exc}"
                    ) from fallback_exc
        return results

    @property
    def primary_cooldown_remaining(self) -> int:
        with self._lock:
            return self._primary_cooldown_remaining

    def _classify_with_fallback(self, title: str, description: str | None = None) -> ClassificationResult:
        self._wait_if_needed()
        result = self.fallback(title, description)
        self.last_backend_used = self.fallback_name
        self._consume_primary_cooldown()
        return result

    def _classify_many_with_fallback(self, items: list[ClassificationBatchInput]) -> list[ClassificationResult]:
        if hasattr(self.fallback, "classify_batch"):
            self._wait_if_needed()
            results = self.fallback.classify_batch(items)
        else:
            results = []
            for item in items:
                self._wait_if_needed()
                results.append(self.fallback(item.title, item.description))
        self.last_backend_used = self.fallback_name
        self._consume_primary_cooldown(len(items))
        return results

    def _should_skip_primary(self) -> bool:
        with self._lock:
            return self._primary_cooldown_remaining > 0

    def _set_primary_cooldown(self) -> None:
        with self._lock:
            self._primary_cooldown_remaining = max(
                self._primary_cooldown_remaining,
                self.primary_rate_limit_cooldown_count,
            )

    def _consume_primary_cooldown(self, count: int = 1) -> None:
        with self._lock:
            if self._primary_cooldown_remaining > 0:
                self._primary_cooldown_remaining = max(0, self._primary_cooldown_remaining - count)

    @staticmethod
    def _is_primary_rate_limited(exc: Exception) -> bool:
        if isinstance(exc, GeminiRateLimitError):
            return True
        return "429 Too Many Requests" in str(exc)

    def _wait_if_needed(self) -> None:
        with self._lock:
            now = time.monotonic()
            if self._last_call_monotonic is not None:
                elapsed = now - self._last_call_monotonic
                if elapsed < self.min_interval_seconds:
                    time.sleep(self.min_interval_seconds - elapsed)
            self._last_call_monotonic = time.monotonic()
