from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from typing import Any

from app.config import get_settings


_FLOW_ID = os.environ.get("LOG_FLOW_ID") or str(uuid.uuid4())
_FLOW = os.environ.get("LOG_FLOW") or "manual"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            "message": record.getMessage(),
            "flow": _FLOW,
            "flow_id": _FLOW_ID,
        }
        extras = getattr(record, "extras", None)
        if extras:
            payload.update({key: value for key, value in extras.items() if value is not None})
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class PrettyFormatter(logging.Formatter):
    COLORS = {"DEBUG": "\033[36m", "INFO": "\033[32m", "WARNING": "\033[33m", "ERROR": "\033[31m", "CRITICAL": "\033[35m"}
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        ts = time.strftime("%H:%M:%S", time.gmtime(record.created))
        event = getattr(record, "event", "")
        extras = getattr(record, "extras", {}) or {}
        extras_str = " ".join(f"\033[90m{k}=\033[0m{value}" for k, value in extras.items() if value is not None)
        return f"{color}{record.levelname:<7}{self.RESET} \033[90m{ts}\033[0m \033[1m{record.name}\033[0m {event} {record.getMessage()} {extras_str}".rstrip()


class AppLogger:
    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    def _emit(self, level: int, event: str, message: str, **fields: Any) -> None:
        self._logger.log(level, message, extra={"event": event, "extras": fields})

    def debug(self, event: str, message: str, **fields: Any) -> None:
        self._emit(logging.DEBUG, event, message, **fields)

    def info(self, event: str, message: str, **fields: Any) -> None:
        self._emit(logging.INFO, event, message, **fields)

    def warning(self, event: str, message: str, **fields: Any) -> None:
        self._emit(logging.WARNING, event, message, **fields)

    def error(self, event: str, message: str, **fields: Any) -> None:
        self._emit(logging.ERROR, event, message, **fields)


def configure_logging() -> None:
    settings = get_settings()
    fmt = settings.log_format if settings.log_format != "auto" else ("json" if settings.app_env == "production" else "pretty")
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(PrettyFormatter() if fmt == "pretty" else JsonFormatter())
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    for noisy_logger in ("pika", "httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)


configure_logging()


def get_logger(component: str) -> AppLogger:
    return AppLogger(component)
