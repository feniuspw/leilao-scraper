from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pika
import psycopg

from app.config import get_settings
from app.db import PostgresDatabase


class HealthSnapshotService:
    def __init__(self, *, database: PostgresDatabase | None = None) -> None:
        self.database = database or PostgresDatabase()
        self.settings = get_settings()

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        db_state = self._database_state()
        rabbit_state = self._rabbit_state()
        heartbeat_state = self._heartbeat_state(db_state["ok"])
        ok = db_state["ok"] and rabbit_state["ok"] and heartbeat_state["ok"]
        return (200 if ok else 503), {
            "status": "ok" if ok else "error",
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "database": db_state,
            "rabbitmq": rabbit_state,
            "heartbeats": heartbeat_state,
        }

    def _database_state(self) -> dict[str, Any]:
        try:
            with self.database.connection() as conn:
                conn.execute("SELECT 1").fetchone()
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _rabbit_state(self) -> dict[str, Any]:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(self.settings.rabbitmq_url))
            connection.close()
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _heartbeat_state(self, database_ok: bool) -> dict[str, Any]:
        if not database_ok:
            return {"ok": False, "reason": "database_unavailable", "components": []}
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT service_name, component_type, status, last_success_at, last_error_at,
                       last_error_code, last_error_message, updated_at, metadata_json
                FROM service_heartbeats
                ORDER BY service_name
                """
            ).fetchall()
        if not rows:
            return {"ok": False, "reason": "no_heartbeats", "components": []}
        components = []
        overall_ok = True
        now = datetime.now(timezone.utc)
        for row in rows:
            item = dict(row)
            age_seconds = None
            last_success = item.get("last_success_at")
            if last_success is not None:
                age_seconds = max(0, int((now - last_success).total_seconds()))
            stale = age_seconds is None or age_seconds > self._max_age_for(item["service_name"])
            component_ok = item["status"] == "ok" and not stale
            overall_ok = overall_ok and component_ok
            item["age_seconds"] = age_seconds
            item["stale"] = stale
            item["ok"] = component_ok
            components.append(item)
        return {"ok": overall_ok, "components": components}

    def _max_age_for(self, service_name: str) -> int:
        mapping = {
            "pipeline.discovery.front_pages": self.settings.heartbeat_max_age_pipeline_seconds,
            "pipeline.discovery.new_auctions": self.settings.heartbeat_max_age_pipeline_seconds,
            "worker.detail": self.settings.heartbeat_max_age_worker_seconds,
            "worker.persist": self.settings.heartbeat_max_age_worker_seconds,
            "worker.classify": self.settings.heartbeat_max_age_worker_seconds,
            "api.health": self.settings.heartbeat_max_age_api_seconds,
        }
        return mapping.get(service_name, self.settings.heartbeat_max_age_worker_seconds)
