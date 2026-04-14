from __future__ import annotations

from app.db import PostgresDatabase
from app.repositories.postgres import PostgresRepository


class FakeCursor:
    def __init__(self, *, one=None, many=None) -> None:
        self._one = one
        self._many = many or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._many


class FakeConnection:
    def __init__(self, cursors: list[FakeCursor] | None = None) -> None:
        self.cursors = cursors or []
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, query: str, params: tuple):
        self.calls.append((query, params))
        if self.cursors:
            return self.cursors.pop(0)
        return FakeCursor()


def test_insert_builds_expected_query_and_returns_row() -> None:
    conn = FakeConnection([FakeCursor(one={"id": 1, "title": "PS2"})])
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    row = repo.insert(
        table="auction_items",
        data={"title": "PS2", "auction_id": "60142"},
    )

    assert row == {"id": 1, "title": "PS2"}
    assert conn.calls == [
        (
            "INSERT INTO auction_items (title, auction_id) VALUES (%s, %s) RETURNING *",
            ("PS2", "60142"),
        )
    ]


def test_get_by_id_builds_expected_query() -> None:
    conn = FakeConnection([FakeCursor(one={"id": 10})])
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    row = repo.get_by_id(table="auction_items", id_value=10)

    assert row == {"id": 10}
    assert conn.calls == [("SELECT * FROM auction_items WHERE id = %s", (10,))]


def test_find_all_supports_where_order_by_and_limit() -> None:
    conn = FakeConnection([FakeCursor(many=[{"id": 1}, {"id": 2}])])
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    rows = repo.find_all(
        table="auction_items",
        where={"auction_id": "60142", "state": "SP"},
        order_by="id DESC",
        limit=2,
    )

    assert rows == [{"id": 1}, {"id": 2}]
    assert conn.calls == [
        (
            "SELECT * FROM auction_items WHERE auction_id = %s AND state = %s ORDER BY id DESC LIMIT %s",
            ("60142", "SP", 2),
        )
    ]


def test_update_builds_expected_query_and_returns_rows() -> None:
    conn = FakeConnection([FakeCursor(many=[{"id": 1, "price": "300.00"}])])
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    rows = repo.update(
        table="auction_items",
        data={"price": "300.00", "bid_count": 2},
        where={"id": 1},
    )

    assert rows == [{"id": 1, "price": "300.00"}]
    assert conn.calls == [
        (
            "UPDATE auction_items SET price = %s, bid_count = %s WHERE id = %s RETURNING *",
            ("300.00", 2, 1),
        )
    ]


def test_delete_builds_expected_query() -> None:
    conn = FakeConnection()
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    rows = repo.delete(table="auction_items", where={"id": 1})

    assert rows == []
    assert conn.calls == [("DELETE FROM auction_items WHERE id = %s", (1,))]


def test_repository_rejects_invalid_identifier() -> None:
    conn = FakeConnection()
    repo = PostgresRepository(conn)  # type: ignore[arg-type]

    try:
        repo.find_all(table="auction-items")
    except ValueError as exc:
        assert "invalid identifier" in str(exc)
    else:
        raise AssertionError("expected invalid identifier error")


def test_database_uses_explicit_database_url(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class DummyContext:
        def __enter__(self):
            return "CONN"

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_connect(database_url: str, *, row_factory):
        captured["database_url"] = database_url
        captured["row_factory"] = row_factory
        return DummyContext()

    monkeypatch.setattr("app.db.connect", fake_connect)

    database = PostgresDatabase(database_url="postgresql://example/test")
    with database.connection() as conn:
        assert conn == "CONN"

    assert captured["database_url"] == "postgresql://example/test"
