from __future__ import annotations

from pathlib import Path

from app.classification import FallbackClassifier, GeminiClassifier
from app.classification.gemini_classifier import GeminiRateLimitError
from app.entities import ClassificationBatchInput, ClassificationBatchResult


AGENT_DIR = str(Path(__file__).resolve().parent.parent / "classification_agent")


def test_gemini_classifier_parses_success_payload() -> None:
    classifier = GeminiClassifier(
        api_key="test-key",
        agent_dir=AGENT_DIR,
        requester=lambda url, headers, payload, timeout: {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": """
                                {
                                  "status": "classified",
                                  "category": "game",
                                  "subcategory": "single_game",
                                  "attributes_json": {
                                    "platform": "playstation_2",
                                    "media_format": null,
                                    "bundle_scope": null
                                  },
                                  "error_code": null,
                                  "reason": "jogo identificado"
                                }
                                """
                            }
                        ]
                    }
                }
            ]
        },
    )

    result = classifier.classify("Jogo de PS2", "Mídia avulsa")

    assert result.status == "classified"
    assert result.category == "game"
    assert result.attributes_json["platform"] == "playstation_2"


def test_fallback_classifier_uses_fallback_on_primary_failure() -> None:
    classifier = FallbackClassifier(
        primary=lambda title, description: (_ for _ in ()).throw(RuntimeError("gemini failed")),
        fallback=lambda title, description: GeminiClassifier(
            api_key="test-key",
            agent_dir=AGENT_DIR,
            requester=lambda url, headers, payload, timeout: {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": """
                                    {
                                      "status": "classified",
                                      "category": "console",
                                      "subcategory": "home_console",
                                      "attributes_json": {
                                        "platform": "playstation_2",
                                        "media_format": null,
                                        "bundle_scope": null
                                      },
                                      "error_code": null,
                                      "reason": "console identificado"
                                    }
                                    """
                                }
                            ]
                        }
                    }
                ]
            },
        ).classify(title, description),
        primary_name="gemini",
        fallback_name="claude",
        min_interval_seconds=0,
    )

    result = classifier.classify("PS2", "Console")

    assert result.status == "classified"
    assert result.category == "console"
    assert classifier.last_backend_used == "claude"


def test_fallback_classifier_enters_cooldown_after_rate_limit() -> None:
    primary_calls = {"count": 0}
    fallback_calls = {"count": 0}

    def primary(title, description):
        primary_calls["count"] += 1
        if primary_calls["count"] == 1:
            raise GeminiRateLimitError("429 Too Many Requests")
        return GeminiClassifier(
            api_key="test-key",
            agent_dir=AGENT_DIR,
            requester=lambda url, headers, payload, timeout: {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": """
                                    {
                                      "status": "classified",
                                      "category": "console",
                                      "subcategory": "home_console",
                                      "attributes_json": {
                                        "platform": "playstation_2",
                                        "media_format": null,
                                        "bundle_scope": null
                                      },
                                      "error_code": null,
                                      "reason": "console identificado"
                                    }
                                    """
                                }
                            ]
                        }
                    }
                ]
            },
        ).classify(title, description)

    def fallback(title, description):
        fallback_calls["count"] += 1
        return GeminiClassifier(
            api_key="test-key",
            agent_dir=AGENT_DIR,
            requester=lambda url, headers, payload, timeout: {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": """
                                    {
                                      "status": "classified",
                                      "category": "game",
                                      "subcategory": "single_game",
                                      "attributes_json": {
                                        "platform": "playstation_2",
                                        "media_format": "disc",
                                        "bundle_scope": null
                                      },
                                      "error_code": null,
                                      "reason": "jogo identificado"
                                    }
                                    """
                                }
                            ]
                        }
                    }
                ]
            },
        ).classify(title, description)

    classifier = FallbackClassifier(
        primary=primary,
        fallback=fallback,
        primary_name="gemini",
        fallback_name="claude",
        min_interval_seconds=0,
        primary_rate_limit_cooldown_count=2,
    )

    result1 = classifier.classify("PS2", "Console")
    result2 = classifier.classify("PS2", "Console")
    result3 = classifier.classify("PS2", "Console")
    result4 = classifier.classify("PS2", "Console")

    assert result1.status == "classified"
    assert result2.status == "classified"
    assert result3.status == "classified"
    assert result4.status == "classified"
    assert primary_calls["count"] == 3
    assert fallback_calls["count"] == 2
    assert classifier.primary_cooldown_remaining == 0


def test_fallback_classifier_uses_batch_fallback_during_cooldown() -> None:
    class BatchFallback:
        def __init__(self) -> None:
            self.calls = 0

        def classify(self, title, description):
            raise AssertionError("single-item fallback should not be used")

        def classify_batch(self, items):
            self.calls += 1
            return [
                ClassificationBatchResult(
                    item_db_id=item.item_db_id,
                    status="classified",
                    category="game",
                    subcategory="single_game",
                    attributes_json={"platform": "playstation_2", "media_format": None, "bundle_scope": None},
                    error_code=None,
                    reason="ok",
                )
                for item in items
            ]

    fallback = BatchFallback()
    classifier = FallbackClassifier(
        primary=lambda title, description: (_ for _ in ()).throw(GeminiRateLimitError("429 Too Many Requests")),
        fallback=fallback,
        primary_name="gemini",
        fallback_name="claude",
        min_interval_seconds=0,
        primary_rate_limit_cooldown_count=20,
    )

    results = classifier.classify_many(
        [
            ClassificationBatchInput(item_db_id=1, title="PS2", description="Console"),
            ClassificationBatchInput(item_db_id=2, title="Jogo PS2", description="DVD"),
        ]
    )

    assert len(results) == 2
    assert fallback.calls == 1
    assert classifier.last_backend_used == "claude"
    assert classifier.primary_cooldown_remaining == 18
