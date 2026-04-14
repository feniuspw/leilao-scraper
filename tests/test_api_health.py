from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import app


class FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=None):
        class Cursor:
            def fetchone(self_inner):
                return None
            def fetchall(self_inner):
                return []
        return Cursor()

    def commit(self):
        return None


def test_health_endpoint_uses_snapshot_service(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.HealthSnapshotService",
        lambda: type("HS", (), {"snapshot": lambda self: (503, {"status": "error", "database": {"ok": False}})})(),
    )
    monkeypatch.setattr("app.api.get_connection", lambda: FakeConn())
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "error"
