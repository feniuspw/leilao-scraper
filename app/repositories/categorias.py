from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass

from psycopg import Connection


@dataclass(frozen=True)
class Categoria:
    id: int
    source: str
    segmento: str
    nome: str
    slug: str
    tp_hex: str
    enabled: bool
    priority: int


def _slugify(segmento: str, nome: str) -> str:
    def norm(value: str) -> str:
        normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()

    return f"{norm(segmento)}__{norm(nome)}"


class CategoriasRepository:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def upsert_from_json(self, path: str, *, source: str = "leiloesbr") -> int:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)

        rows: list[tuple[str, str, str, str, str]] = []
        for entry in data:
            segmento = entry["segmento"]
            for categoria in entry["categorias"]:
                rows.append(
                    (
                        source,
                        segmento,
                        categoria["nome"],
                        _slugify(segmento, categoria["nome"]),
                        categoria["tp_hex"].upper(),
                    )
                )

        with self.conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO categorias (source, segmento, nome, slug, tp_hex)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (source, tp_hex) DO UPDATE
                SET segmento = EXCLUDED.segmento,
                    nome = EXCLUDED.nome,
                    slug = EXCLUDED.slug
                """,
                rows,
            )
        return len(rows)

    def list_enabled(self, *, source: str = "leiloesbr") -> list[Categoria]:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, source, segmento, nome, slug, tp_hex, enabled, priority
                FROM categorias
                WHERE source = %s AND enabled = TRUE
                ORDER BY last_seen_at NULLS FIRST, priority ASC, id ASC
                """,
                (source,),
            )
            return [Categoria(**row) for row in cur.fetchall()]

    def list_all(self, *, source: str = "leiloesbr", segmento: str | None = None) -> list[Categoria]:
        params: list[object] = [source]
        query = """
            SELECT id, source, segmento, nome, slug, tp_hex, enabled, priority
            FROM categorias
            WHERE source = %s
        """
        if segmento is not None:
            query += " AND segmento = %s"
            params.append(segmento)
        query += " ORDER BY segmento ASC, nome ASC"
        with self.conn.cursor() as cur:
            cur.execute(query, params)
            return [Categoria(**row) for row in cur.fetchall()]

    def get_by_slug(self, slug: str, *, source: str = "leiloesbr") -> Categoria | None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, source, segmento, nome, slug, tp_hex, enabled, priority
                FROM categorias
                WHERE source = %s AND slug = %s
                """,
                (source, slug),
            )
            row = cur.fetchone()
        return Categoria(**row) if row else None

    def mark_seen(self, categoria_id: int) -> None:
        with self.conn.cursor() as cur:
            cur.execute("UPDATE categorias SET last_seen_at = NOW() WHERE id = %s", (categoria_id,))

    def set_enabled(self, slug: str, enabled: bool, *, source: str = "leiloesbr") -> bool:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE categorias
                SET enabled = %s
                WHERE source = %s AND slug = %s
                """,
                (enabled, source, slug),
            )
            return cur.rowcount > 0
