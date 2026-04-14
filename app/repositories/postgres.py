from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from psycopg import Connection


IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ORDER_BY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\s+(?:ASC|DESC))?$", re.IGNORECASE)


class PostgresRepository:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def insert(
        self,
        *,
        table: str,
        data: Mapping[str, Any],
        returning: str | None = "*",
    ) -> dict[str, Any] | None:
        table_name = self._validate_identifier(table)
        columns = [self._validate_identifier(column) for column in data.keys()]
        placeholders = ", ".join(["%s"] * len(columns))
        values = tuple(data.values())
        returning_sql = self._build_returning(returning)
        query = (
            f"INSERT INTO {table_name} ({', '.join(columns)}) "
            f"VALUES ({placeholders}){returning_sql}"
        )
        cursor = self.conn.execute(query, values)
        return cursor.fetchone() if returning is not None else None

    def get_by_id(
        self,
        *,
        table: str,
        id_value: Any,
        id_column: str = "id",
    ) -> dict[str, Any] | None:
        table_name = self._validate_identifier(table)
        id_name = self._validate_identifier(id_column)
        cursor = self.conn.execute(
            f"SELECT * FROM {table_name} WHERE {id_name} = %s",
            (id_value,),
        )
        return cursor.fetchone()

    def find_one(
        self,
        *,
        table: str,
        where: Mapping[str, Any] | None = None,
        order_by: str | None = None,
    ) -> dict[str, Any] | None:
        rows = self.find_all(table=table, where=where, order_by=order_by, limit=1)
        return rows[0] if rows else None

    def find_all(
        self,
        *,
        table: str,
        where: Mapping[str, Any] | None = None,
        order_by: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        table_name = self._validate_identifier(table)
        query = f"SELECT * FROM {table_name}"
        params: list[Any] = []

        where_sql, where_params = self._build_where_clause(where)
        query += where_sql
        params.extend(where_params)

        if order_by:
            query += f" ORDER BY {self._validate_order_by(order_by)}"

        if limit is not None:
            query += " LIMIT %s"
            params.append(limit)

        cursor = self.conn.execute(query, tuple(params))
        return list(cursor.fetchall())

    def update(
        self,
        *,
        table: str,
        data: Mapping[str, Any],
        where: Mapping[str, Any],
        returning: str | None = "*",
    ) -> list[dict[str, Any]]:
        if not data:
            raise ValueError("update data cannot be empty")
        table_name = self._validate_identifier(table)
        set_parts = []
        params: list[Any] = []
        for column, value in data.items():
            column_name = self._validate_identifier(column)
            set_parts.append(f"{column_name} = %s")
            params.append(value)

        where_sql, where_params = self._build_where_clause(where)
        params.extend(where_params)
        returning_sql = self._build_returning(returning)
        query = (
            f"UPDATE {table_name} SET {', '.join(set_parts)}"
            f"{where_sql}{returning_sql}"
        )
        cursor = self.conn.execute(query, tuple(params))
        return list(cursor.fetchall()) if returning is not None else []

    def delete(
        self,
        *,
        table: str,
        where: Mapping[str, Any],
        returning: str | None = None,
    ) -> list[dict[str, Any]]:
        table_name = self._validate_identifier(table)
        where_sql, where_params = self._build_where_clause(where)
        returning_sql = self._build_returning(returning)
        query = f"DELETE FROM {table_name}{where_sql}{returning_sql}"
        cursor = self.conn.execute(query, tuple(where_params))
        return list(cursor.fetchall()) if returning is not None else []

    @staticmethod
    def _build_where_clause(where: Mapping[str, Any] | None) -> tuple[str, list[Any]]:
        if not where:
            return "", []
        parts = []
        params: list[Any] = []
        for column, value in where.items():
            column_name = PostgresRepository._validate_identifier(column)
            parts.append(f"{column_name} = %s")
            params.append(value)
        return f" WHERE {' AND '.join(parts)}", params

    @staticmethod
    def _build_returning(returning: str | None) -> str:
        if returning is None:
            return ""
        if returning == "*":
            return " RETURNING *"
        return f" RETURNING {PostgresRepository._validate_identifier(returning)}"

    @staticmethod
    def _validate_identifier(value: str) -> str:
        if not IDENTIFIER_RE.match(value):
            raise ValueError(f"invalid identifier: {value!r}")
        return value

    @staticmethod
    def _validate_order_by(value: str) -> str:
        if not ORDER_BY_RE.match(value):
            raise ValueError(f"invalid order_by: {value!r}")
        return value
