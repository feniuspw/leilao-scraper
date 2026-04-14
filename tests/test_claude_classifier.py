from __future__ import annotations

from pathlib import Path

from app.classification import ClaudeClassifier
from app.entities import ClassificationBatchInput


AGENT_DIR = str(Path(__file__).resolve().parent.parent / "classification_agent")


def test_claude_classifier_parses_success_payload() -> None:
    classifier = ClaudeClassifier(
        agent_dir=AGENT_DIR,
        executor=lambda args, prompt, cwd: """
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
        """,
    )

    result = classifier.classify("PS2", "Console")

    assert result.status == "classified"
    assert result.category == "console"
    assert result.attributes_json["platform"] == "playstation_2"


def test_claude_classifier_passes_model_flag() -> None:
    captured = {}

    def executor(args, prompt, cwd):
        captured["args"] = args
        return """
        {
          "status": "classified",
          "category": "game",
          "subcategory": "single_game",
          "attributes_json": {
            "platform": "playstation_2",
            "media_format": "dvd",
            "bundle_scope": null
          },
          "error_code": null,
          "reason": "jogo identificado"
        }
        """

    classifier = ClaudeClassifier(
        agent_dir=AGENT_DIR,
        model="claude-haiku-4-5-20251001",
        executor=executor,
    )

    result = classifier.classify("Jogo de PS2 em DVD", "Midia")

    assert result.status == "classified"
    assert captured["args"] == ["claude", "--model", "claude-haiku-4-5-20251001", "-p"]


def test_claude_classifier_normalizes_missing_status() -> None:
    classifier = ClaudeClassifier(
        agent_dir=AGENT_DIR,
        executor=lambda args, prompt, cwd: """
        {
          "category": "bundle",
          "subcategory": "partial_kit",
          "attributes_json": {
            "platform": "unknown",
            "media_format": null,
            "bundle_scope": "unknown"
          },
          "error_code": null,
          "reason": "kit identificado"
        }
        """,
    )

    result = classifier.classify("Kit", "Console na caixa")

    assert result.status == "classified"
    assert result.category == "bundle"


def test_claude_classifier_normalizes_ok_status() -> None:
    classifier = ClaudeClassifier(
        agent_dir=AGENT_DIR,
        executor=lambda args, prompt, cwd: """
        {
          "status": "ok",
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
        """,
    )

    result = classifier.classify("PS2", "Console")

    assert result.status == "classified"


def test_claude_classifier_batch_prompt_requires_n_results() -> None:
    captured = {}

    def executor(args, prompt, cwd):
        captured["prompt"] = prompt
        return """
        [
          {
            "item_db_id": 1,
            "status": "classified",
            "category": "game",
            "subcategory": "disc_game",
            "attributes_json": {
              "platform": "playstation_2",
              "media_format": "dvd",
              "bundle_scope": null
            },
            "error_code": null,
            "reason": "jogo identificado"
          },
          {
            "item_db_id": 2,
            "status": "error",
            "category": null,
            "subcategory": null,
            "attributes_json": {
              "platform": null,
              "media_format": null,
              "bundle_scope": null
            },
            "error_code": "non_gaming_item",
            "reason": "fora do domínio"
          }
        ]
        """

    classifier = ClaudeClassifier(agent_dir=AGENT_DIR, executor=executor)

    results = classifier.classify_batch(
        [
            ClassificationBatchInput(item_db_id=1, title="Jogo PS2", description="DVD"),
            ClassificationBatchInput(item_db_id=2, title="Vaso decorativo", description="Vidro"),
        ]
    )

    assert "Você receberá exatamente 2 itens" in captured["prompt"]
    assert "deve retornar exatamente 2 classificações" in captured["prompt"]
    assert "o array final deve ter exatamente 2 objetos" in captured["prompt"]
    assert [result.item_db_id for result in results] == [1, 2]
