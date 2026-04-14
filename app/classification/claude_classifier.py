from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Callable

from app.classification.prompt_builder import build_batch_classification_prompt, build_classification_prompt
from app.classification.validator import ClassificationValidator
from app.entities import ClassificationBatchInput, ClassificationBatchResult, ClassificationResult


class ClaudeClassifier:
    def __init__(
        self,
        *,
        claude_command: str = "claude",
        model: str | None = None,
        agent_dir: str | None = None,
        executor: Callable[[list[str], str, str], str] | None = None,
    ) -> None:
        self.claude_command = claude_command
        self.model = model
        self.agent_dir = Path(agent_dir or Path(__file__).resolve().parents[2] / "classification_agent")
        self.executor = executor or self._run_claude
        self.validator = ClassificationValidator()

    def classify(self, title: str, description: str | None = None) -> ClassificationResult:
        prompt = build_classification_prompt(agent_dir=self.agent_dir, title=title, description=description)
        raw_output = self.executor(self._command_args(), prompt, str(self.agent_dir))
        payload = self._normalize_payload(json.loads(self._extract_json(raw_output)))
        result = ClassificationResult.model_validate(payload)
        return self.validator.normalize(result)

    def classify_batch(self, items: list[ClassificationBatchInput]) -> list[ClassificationBatchResult]:
        if not items:
            return []
        prompt = build_batch_classification_prompt(
            agent_dir=self.agent_dir,
            items=[
                {
                    "item_db_id": item.item_db_id,
                    "title": item.title,
                    "description": item.description,
                }
                for item in items
            ],
        )
        raw_output = self.executor(self._command_args(), prompt, str(self.agent_dir))
        payload = json.loads(self._extract_json(raw_output))
        if not isinstance(payload, list):
            raise RuntimeError("claude batch classifier must return a JSON array")
        results = [
            ClassificationBatchResult.model_validate(self._normalize_payload(dict(item_payload)))
            for item_payload in payload
        ]
        expected_ids = [item.item_db_id for item in items]
        actual_ids = [item.item_db_id for item in results]
        if actual_ids != expected_ids:
            raise RuntimeError(
                f"claude batch classifier returned mismatched item_db_id order: expected {expected_ids}, got {actual_ids}"
            )
        return [
            ClassificationBatchResult.model_validate(
                {
                    **result.model_dump(mode="python"),
                    **self.validator.normalize(
                        ClassificationResult.model_validate(result.model_dump(mode="python"))
                    ).model_dump(mode="python"),
                }
            )
            for result in results
        ]

    def _command_args(self) -> list[str]:
        args = [self.claude_command]
        if self.model:
            args.extend(["--model", self.model])
        args.append("-p")
        return args

    @staticmethod
    def _extract_json(raw_output: str) -> str:
        text = raw_output.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].strip().startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        array_start = text.find("[")
        array_end = text.rfind("]")
        if array_start != -1 and array_end > array_start:
            return text[array_start : array_end + 1]
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return text[start : end + 1]
        return text

    def _run_claude(self, args: list[str], prompt: str, cwd: str) -> str:
        result = subprocess.run(
            args,
            input=prompt,
            text=True,
            capture_output=True,
            cwd=cwd,
            check=False,
        )
        body = (result.stdout or "").strip()
        if result.returncode != 0:
            stderr = result.stderr.strip() or body or "claude execution failed"
            raise RuntimeError(stderr)
        if not body:
            raise RuntimeError("claude returned empty classification output")
        return body

    @staticmethod
    def _normalize_payload(payload: dict) -> dict:
        normalized = dict(payload)
        status = normalized.get("status")
        if status == "ok":
            normalized["status"] = "classified"
        elif status is None:
            if normalized.get("error_code"):
                normalized["status"] = "error"
            elif normalized.get("category") or normalized.get("subcategory"):
                normalized["status"] = "classified"
        return normalized
