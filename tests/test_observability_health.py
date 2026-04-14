from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.observability.health import HealthSnapshotService


class FakeDatabase:
    def __init__(self, rows, fail=False) -> None:
        self.rows = rows
        self.fail = fail

    class _Conn:
        def __init__(self, rows, fail) -> None:
            self.rows = rows
            self.fail = fail

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, query, params=None):
            if self.fail:
                raise RuntimeError("db down")
            class Cursor:
                def __init__(self, rows) -> None:
                    self.rows = rows
                def fetchone(self):
                    return {"?column?": 1}
                def fetchall(self):
                    return self.rows
            if "FROM service_heartbeats" in query:
                return Cursor(self.rows)
            return Cursor([])

    def connection(self):
        return self._Conn(self.rows, self.fail)


def test_health_snapshot_reports_stale_heartbeat(monkeypatch) -> None:
    stale = datetime.now(timezone.utc) - timedelta(hours=2)
    rows = [{
        "service_name": "worker.detail",
        "component_type": "worker",
        "status": "ok",
        "last_success_at": stale,
        "last_error_at": None,
        "last_error_code": None,
        "last_error_message": None,
        "updated_at": stale,
        "metadata_json": None,
    }]
    service = HealthSnapshotService(database=FakeDatabase(rows))  # type: ignore[arg-type]
    monkeypatch.setattr(service, "_rabbit_state", lambda: {"ok": True})
    status_code, payload = service.snapshot()
    assert status_code == 503
    assert payload["heartbeats"]["components"][0]["stale"] is True


def test_health_snapshot_reports_ok_when_dependencies_and_heartbeats_are_healthy(monkeypatch) -> None:
    fresh = datetime.now(timezone.utc)
    rows = [{
        "service_name": "worker.detail",
        "component_type": "worker",
        "status": "ok",
        "last_success_at": fresh,
        "last_error_at": None,
        "last_error_code": None,
        "last_error_message": None,
        "updated_at": fresh,
        "metadata_json": None,
    }]
    service = HealthSnapshotService(database=FakeDatabase(rows))  # type: ignore[arg-type]
    monkeypatch.setattr(service, "_rabbit_state", lambda: {"ok": True})
    status_code, payload = service.snapshot()
    assert status_code == 200
    assert payload["status"] == "ok"
