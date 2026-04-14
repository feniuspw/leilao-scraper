from __future__ import annotations

from app.classification import CodexClassifier


def test_codex_classifier_parses_success_payload() -> None:
    classifier = CodexClassifier(
        agent_dir="/tmp",
        executor=lambda args, prompt, cwd: """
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
        """,
    )

    result = classifier.classify("Jogo de PS2", "Mídia avulsa")

    assert result.status == "classified"
    assert result.category == "game"
    assert result.attributes_json == {
        "platform": "playstation_2",
        "media_format": None,
        "bundle_scope": None,
    }


def test_codex_classifier_strips_fenced_json() -> None:
    classifier = CodexClassifier(
        agent_dir="/tmp",
        executor=lambda args, prompt, cwd: """```json
        {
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
        ```""",
    )

    result = classifier.classify("Faisão de Murano", "Escultura em vidro")

    assert result.status == "error"
    assert result.error_code == "non_gaming_item"
