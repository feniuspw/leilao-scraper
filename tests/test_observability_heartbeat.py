from __future__ import annotations

from app.observability.heartbeat import HeartbeatService


class FakeConnection:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def execute(self, query: str, params=None):
        self.calls.append((query, params))
        class DummyCursor:
            def fetchall(self_inner):
                return []
        return DummyCursor()


def test_mark_success_upserts_ok_status() -> None:
    conn = FakeConnection()
    service = HeartbeatService(conn)  # type: ignore[arg-type]

    service.mark_success(service_name="worker.detail", component_type="worker", metadata={"count": 1})

    query, params = conn.calls[0]
    assert "INSERT INTO service_heartbeats" in query
    assert params[0] == "worker.detail"
    assert params[2] == "ok"


def test_mark_error_upserts_error_status() -> None:
    conn = FakeConnection()
    service = HeartbeatService(conn)  # type: ignore[arg-type]

    service.mark_error(
        service_name="worker.classify",
        component_type="worker",
        error_code="classifier_execution_failed",
        error_message="boom",
    )

    query, params = conn.calls[0]
    assert "INSERT INTO service_heartbeats" in query
    assert params[0] == "worker.classify"
    assert params[2] == "error"
    assert params[5] == "classifier_execution_failed"
