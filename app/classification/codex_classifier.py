from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from app.classification.prompt_builder import build_classification_prompt
from app.classification.validator import ClassificationValidator
from app.entities import ClassificationResult


class CodexClassifier:
    def __init__(
        self,
        *,
        codex_command: str = "codex",
        agent_dir: str | None = None,
        executor: Callable[[list[str], str, str], str] | None = None,
    ) -> None:
        self.codex_command = codex_command
        self.agent_dir = Path(agent_dir or Path(__file__).resolve().parents[2] / "classification_agent")
        self.schema_path = self.agent_dir / "classification_output.schema.json"
        self.executor = executor or self._run_codex
        self.validator = ClassificationValidator()

    def classify(self, title: str, description: str | None = None) -> ClassificationResult:
        prompt = build_classification_prompt(agent_dir=self.agent_dir, title=title, description=description)
        raw_output = self.executor(self._command_args(), prompt, str(self.agent_dir))
        result = ClassificationResult.model_validate_json(self._extract_json(raw_output))
        return self.validator.normalize(result)

    def _command_args(self) -> list[str]:
        return [
            self.codex_command,
            "exec",
            "--skip-git-repo-check",
            "--color",
            "never",
            "-C",
            str(self.agent_dir),
            "--output-schema",
            str(self.schema_path),
        ]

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
        return text

    def _run_codex(self, args: list[str], prompt: str, cwd: str) -> str:
        with tempfile.NamedTemporaryFile("r+", encoding="utf-8", suffix=".json", delete=True) as output_file:
            command = [*args, "-o", output_file.name, "-"]
            result = subprocess.run(
                command,
                input=prompt,
                text=True,
                capture_output=True,
                cwd=cwd,
                check=False,
            )
            output_file.seek(0)
            body = output_file.read().strip()
            if result.returncode != 0:
                stderr = result.stderr.strip() or result.stdout.strip() or "codex execution failed"
                raise RuntimeError(stderr)
            if not body:
                raise RuntimeError("codex returned empty classification output")
            return body
