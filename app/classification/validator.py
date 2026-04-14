from __future__ import annotations

from app.classification.taxonomy import (
    ALLOWED_BUNDLE_SCOPES,
    ALLOWED_CATEGORIES,
    ALLOWED_MEDIA_FORMATS,
    ALLOWED_PLATFORMS,
    ALLOWED_SUBCATEGORIES,
)
from app.entities import ClassificationResult


class ClassificationValidationError(ValueError):
    pass


class ClassificationValidator:
    def normalize(self, result: ClassificationResult) -> ClassificationResult:
        if result.status == "error":
            return ClassificationResult(
                status="error",
                category=None,
                subcategory=None,
                attributes_json={},
                error_code=result.error_code or "classification_failure",
                reason=result.reason,
            )

        if result.category not in ALLOWED_CATEGORIES:
            raise ClassificationValidationError(f"invalid category: {result.category}")

        allowed_subcategories = ALLOWED_SUBCATEGORIES[result.category]
        if result.subcategory not in allowed_subcategories:
            raise ClassificationValidationError(
                f"invalid subcategory {result.subcategory!r} for category {result.category!r}"
            )

        attributes = dict(result.attributes_json)
        platform = attributes.get("platform")
        media_format = attributes.get("media_format")
        bundle_scope = attributes.get("bundle_scope")

        if platform is not None and platform not in ALLOWED_PLATFORMS:
            raise ClassificationValidationError(f"invalid platform: {platform}")
        if media_format is not None and media_format not in ALLOWED_MEDIA_FORMATS:
            raise ClassificationValidationError(f"invalid media_format: {media_format}")
        if bundle_scope is not None and bundle_scope not in ALLOWED_BUNDLE_SCOPES:
            raise ClassificationValidationError(f"invalid bundle_scope: {bundle_scope}")

        normalized_attrs = {
            "platform": self._normalize_platform(result.category, platform),
            "media_format": self._normalize_media_format(result.subcategory, media_format),
            "bundle_scope": self._normalize_bundle_scope(result.category, bundle_scope),
        }

        return ClassificationResult(
            status="classified",
            category=result.category,
            subcategory=result.subcategory,
            attributes_json=normalized_attrs,
            error_code=None,
            reason=result.reason,
        )

    @staticmethod
    def _normalize_platform(category: str | None, platform: str | None) -> str | None:
        if category in {"console", "game", "accessory", "component", "documentation", "packaging"}:
            return platform or "unknown"
        return platform

    @staticmethod
    def _normalize_media_format(subcategory: str | None, media_format: str | None) -> str | None:
        inferred = {
            "cartridge_game": "cartridge",
            "disc_game": "disc",
            "digital_media_game": "digital_media",
            "manual": "paper",
            "insert": "paper",
            "catalog": "paper",
        }.get(subcategory)
        return inferred or media_format

    @staticmethod
    def _normalize_bundle_scope(category: str | None, bundle_scope: str | None) -> str | None:
        if category in {"bundle", "lot"}:
            return bundle_scope or "unknown"
        return None
