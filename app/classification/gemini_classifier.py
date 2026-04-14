from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import httpx

from app.classification.prompt_builder import build_classification_prompt
from app.classification.validator import ClassificationValidator
from app.config import get_settings
from app.entities import ClassificationResult


class GeminiRateLimitError(RuntimeError):
    pass


class GeminiClassifier:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.5-flash",
        endpoint: str = "https://generativelanguage.googleapis.com/v1beta/models",
        timeout_seconds: float = 20.0,
        agent_dir: str | None = None,
        requester: Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]] | None = None,
    ) -> None:
        self.api_key = api_key or get_settings().require_gemini_api_key()
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.agent_dir = Path(agent_dir or Path(__file__).resolve().parents[2] / "classification_agent")
        self.schema_path = self.agent_dir / "classification_output.schema.json"
        self.requester = requester or self._request_gemini
        self.validator = ClassificationValidator()

    def classify(self, title: str, description: str | None = None) -> ClassificationResult:
        if not self.api_key:
            raise RuntimeError("gemini api key is not configured")
        prompt = build_classification_prompt(agent_dir=self.agent_dir, title=title, description=description)
        response = self.requester(
            self._url(),
            self._headers(),
            self._payload(prompt),
            self.timeout_seconds,
        )
        raw_output = self._extract_text(response)
        result = ClassificationResult.model_validate_json(raw_output)
        return self.validator.normalize(result)

    def _url(self) -> str:
        return f"{self.endpoint}/{self.model}:generateContent"

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    def _payload(self, prompt: str) -> dict[str, Any]:
        return {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": json.loads(self.schema_path.read_text(encoding="utf-8")),
            },
        }

    @staticmethod
    def _extract_text(response_payload: dict[str, Any]) -> str:
        candidates = response_payload.get("candidates") or []
        if not candidates:
            raise RuntimeError("gemini returned no candidates")
        parts = (((candidates[0] or {}).get("content") or {}).get("parts")) or []
        if not parts or "text" not in parts[0]:
            raise RuntimeError("gemini returned no text part")
        return str(parts[0]["text"]).strip()

    @staticmethod
    def _request_gemini(
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> dict[str, Any]:
        response = httpx.post(url, headers=headers, json=payload, timeout=timeout_seconds)
        if response.status_code == 429:
            raise GeminiRateLimitError(
                f"Client error '429 Too Many Requests' for url '{url}'"
            )
        response.raise_for_status()
        return response.json()
