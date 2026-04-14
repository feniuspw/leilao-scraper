from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb


class HeartbeatService:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def mark_success(
        self,
        *,
        service_name: str,
        component_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        self._upsert(
            service_name=service_name,
            component_type=component_type,
            status="ok",
            last_success_at=now,
            last_error_at=None,
            last_error_code=None,
            last_error_message=None,
            metadata=metadata,
            updated_at=now,
        )

    def mark_error(
        self,
        *,
        service_name: str,
        component_type: str,
        error_code: str,
        error_message: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        self._upsert(
            service_name=service_name,
            component_type=component_type,
            status="error",
            last_success_at=None,
            last_error_at=now,
            last_error_code=error_code,
            last_error_message=error_message,
            metadata=metadata,
            updated_at=now,
        )

    def list_statuses(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT service_name, component_type, status, last_success_at, last_error_at,
                   last_error_code, last_error_message, updated_at, metadata_json
            FROM service_heartbeats
            ORDER BY service_name
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def _upsert(
        self,
        *,
        service_name: str,
        component_type: str,
        status: str,
        last_success_at: datetime | None,
        last_error_at: datetime | None,
        last_error_code: str | None,
        last_error_message: str | None,
        metadata: dict[str, Any] | None,
        updated_at: datetime,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO service_heartbeats (
                service_name,
                component_type,
                status,
                last_success_at,
                last_error_at,
                last_error_code,
                last_error_message,
                updated_at,
                metadata_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (service_name) DO UPDATE
            SET component_type = EXCLUDED.component_type,
                status = EXCLUDED.status,
                last_success_at = COALESCE(EXCLUDED.last_success_at, service_heartbeats.last_success_at),
                last_error_at = EXCLUDED.last_error_at,
                last_error_code = EXCLUDED.last_error_code,
                last_error_message = EXCLUDED.last_error_message,
                updated_at = EXCLUDED.updated_at,
                metadata_json = EXCLUDED.metadata_json
            """,
            (
                service_name,
                component_type,
                status,
                last_success_at,
                last_error_at,
                last_error_code,
                last_error_message,
                updated_at,
                Jsonb(metadata) if metadata is not None else None,
            ),
        )
