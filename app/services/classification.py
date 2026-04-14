from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ClassificationResult:
    category: str | None
    subcategory: str | None


class SimpleClassifier:
    _RULES = [
        (re.compile(r"\bplaystation\s?2\b|\bps2\b", re.IGNORECASE), ("games", "console")),
        (re.compile(r"\batari\s?2600\b", re.IGNORECASE), ("games", "cartridge")),
        (re.compile(r"\bguitar hero\b", re.IGNORECASE), ("games", "accessory")),
        (re.compile(r"\bvideo\s?game|videogame|console\b", re.IGNORECASE), ("games", "console")),
    ]

    def classify(self, title: str, description: str | None = None) -> ClassificationResult:
        haystack = " ".join(filter(None, [title, description or ""]))
        for pattern, result in self._RULES:
            if pattern.search(haystack):
                return ClassificationResult(category=result[0], subcategory=result[1])
        return ClassificationResult(category="other", subcategory="other")
