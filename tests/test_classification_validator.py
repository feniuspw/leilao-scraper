from __future__ import annotations

import pytest

from app.classification.validator import ClassificationValidationError, ClassificationValidator
from app.entities import ClassificationResult


def test_validator_normalizes_known_game_fields() -> None:
    validator = ClassificationValidator()

    result = validator.normalize(
        ClassificationResult(
            status="classified",
            category="game",
            subcategory="cartridge_game",
            attributes_json={
                "platform": "atari_2600",
                "media_format": None,
                "bundle_scope": None,
            },
            reason="cartucho identificado",
        )
    )

    assert result.attributes_json == {
        "platform": "atari_2600",
        "media_format": "cartridge",
        "bundle_scope": None,
    }


def test_validator_rejects_invalid_category_subcategory_combo() -> None:
    validator = ClassificationValidator()

    with pytest.raises(ClassificationValidationError):
        validator.normalize(
            ClassificationResult(
                status="classified",
                category="console",
                subcategory="controller",
                attributes_json={
                    "platform": "playstation_2",
                    "media_format": None,
                    "bundle_scope": None,
                },
                reason="combinação inválida",
            )
        )


def test_validator_normalizes_error_payload() -> None:
    validator = ClassificationValidator()

    result = validator.normalize(
        ClassificationResult(
            status="error",
            error_code="non_gaming_item",
            reason="fora do domínio",
        )
    )

    assert result.category is None
    assert result.attributes_json == {}
