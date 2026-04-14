from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from psycopg import Connection, connect
from psycopg.rows import dict_row

from app.config import get_settings


@contextmanager
def get_connection() -> Iterator[Connection]:
    settings = get_settings()
    with connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


class PostgresDatabase:
    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or get_settings().database_url

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        database_url = self.database_url or get_settings().require_database_url()
        with connect(database_url, row_factory=dict_row) as conn:
            yield conn

    def apply_schema(self, schema_path: str | None = None) -> None:
        target = Path(schema_path or Path(__file__).resolve().parent.parent / "schema.sql")
        sql = target.read_text(encoding="utf-8")
        with self.connection() as conn:
            conn.execute(sql)
            conn.commit()
