from __future__ import annotations

import io
import logging

from app.observability.logger import JsonFormatter, PrettyFormatter


def test_json_logger_outputs_structured_payload() -> None:
    record = logging.LogRecord("svc.worker", logging.INFO, __file__, 1, "hello", (), None)
    record.event = "event_name"
    record.extras = {"item_db_id": 1, "queue": "auction.items.classify"}
    output = JsonFormatter().format(record)
    assert '"logger": "svc.worker"' in output
    assert '"event": "event_name"' in output
    assert '"item_db_id": 1' in output


def test_pretty_logger_outputs_colored_line() -> None:
    record = logging.LogRecord("svc.worker", logging.WARNING, __file__, 1, "hello", (), None)
    record.event = "event_name"
    record.extras = {"queue": "auction.items.classify"}
    output = PrettyFormatter().format(record)
    assert "svc.worker" in output
    assert "event_name" in output
    assert "\033[" in output
