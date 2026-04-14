from __future__ import annotations

import os
import subprocess
import time
from contextlib import closing
from pathlib import Path

import pika
import psycopg
import pytest

from app.config import get_settings
from app.db import PostgresDatabase
from app.queue.rabbitmq import RabbitMQClient
from app.repositories.categorias import CategoriasRepository
from app.scrapers.client import FetchResult
from app.scrapers.normalizers import normalize_page_url
from app.scrapers.runner import LeiloesBrRunner
from app.services.pipeline import DiscoveryPipeline
from app.workers.detail import DetailWorker
from app.workers.persist import PersistWorker
from app.workers.route import RouteWorker
from app.workers.update import UpdateWorker
from tests.conftest import TEST_CATEGORIA, TEST_SEED_URL
from tests.test_leiloesbr_runner import build_page, first_card_from_fixture


class FakeListingClient:
    def __init__(self, html_by_url: dict[str, str]) -> None:
        self.html_by_url = html_by_url

    def fetch_text(self, url: str) -> FetchResult:
        return FetchResult(url=url, html=self.html_by_url[url])


class FakeDetailClient:
    def __init__(self, html: str) -> None:
        self.html = html

    def fetch_text(self, url: str) -> FetchResult:
        return FetchResult(url=url, html=self.html)


def wait_for_services() -> None:
    settings = get_settings()
    deadline = time.time() + 60
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with psycopg.connect(settings.database_url) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            connection.close()
            return
        except Exception as exc:  # pragma: no cover - exercised in real e2e only
            last_error = exc
            time.sleep(2)
    raise RuntimeError("docker services did not become ready") from last_error


def ensure_docker_available(project_root: Path, env: dict[str, str]) -> None:
    try:
        result = subprocess.run(
            ["docker", "info"],
            cwd=project_root,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        pytest.skip("docker is not installed in this environment")
    except subprocess.CalledProcessError as exc:
        output = f"{exc.stdout}\n{exc.stderr}".lower()
        if "permission denied" in output or "operation not permitted" in output:
            pytest.skip("docker daemon is not accessible in this environment")
        raise
    else:
        output = f"{result.stdout}\n{result.stderr}".lower()
        if "permission denied" in output or "operation not permitted" in output:
            pytest.skip("docker daemon is not accessible in this environment")


@pytest.mark.e2e
def test_pipeline_e2e_with_docker_compose() -> None:
    project_root = Path(__file__).resolve().parent.parent
    compose_env = {
        **os.environ,
        "POSTGRES_DB": "leilao_scraper",
        "POSTGRES_USER": "app",
        "POSTGRES_PASSWORD": "e2e-postgres-pass",
        "RABBITMQ_DEFAULT_USER": "app",
        "RABBITMQ_DEFAULT_PASS": "e2e-rabbitmq-pass",
        "GRAFANA_ADMIN_USER": "admin",
        "GRAFANA_ADMIN_PASSWORD": "e2e-grafana-pass",
        "DATABASE_URL": "postgresql://app:e2e-postgres-pass@localhost:55432/leilao_scraper",
        "RABBITMQ_URL": "amqp://app:e2e-rabbitmq-pass@localhost:56730/%2F",
    }
    previous_env = {key: os.environ.get(key) for key in compose_env if key in {"DATABASE_URL", "RABBITMQ_URL"}}
    os.environ["DATABASE_URL"] = compose_env["DATABASE_URL"]
    os.environ["RABBITMQ_URL"] = compose_env["RABBITMQ_URL"]
    ensure_docker_available(project_root, compose_env)
    subprocess.run(
        ["docker", "compose", "up", "-d", "leilao-postgres", "leilao-rabbitmq"],
        cwd=project_root,
        check=True,
        env=compose_env,
    )
    try:
        wait_for_services()
        database = PostgresDatabase()
        database.apply_schema()
        queue = RabbitMQClient()
        queue.purge_all()

        with database.connection() as conn:
            CategoriasRepository(conn).upsert_from_json(str(project_root / "categories.json"))
            conn.execute("TRUNCATE TABLE auction_item_price_history RESTART IDENTITY CASCADE")
            conn.execute("TRUNCATE TABLE auction_items RESTART IDENTITY CASCADE")
            conn.commit()

        listing_page = build_page([first_card_from_fixture("leiloesbr_page_1.html")], [])
        listing_runner = LeiloesBrRunner(
            client=FakeListingClient({normalize_page_url(TEST_SEED_URL): listing_page})
        )
        pipeline = DiscoveryPipeline(runner=listing_runner, queue=queue)

        result = pipeline.publish_front_pages(categoria=TEST_CATEGORIA, max_pages=1, full_scan=False)

        assert len(result.items) == 1
        assert queue.get_queue_message_count(queue.queues["discovered"].name) == 1

        detail_html = (project_root / "tests" / "fixtures" / "leiloesbr_item_detail.html").read_text(
            encoding="utf-8"
        )
        route_worker = RouteWorker(queue=queue, database=database)
        detail_worker = DetailWorker(queue=queue, client=FakeDetailClient(detail_html))
        persist_worker = PersistWorker(queue=queue, database=database)
        update_worker = UpdateWorker(queue=queue, database=database)

        assert route_worker.run_once() == 1
        assert queue.get_queue_message_count(queue.queues["route"].name) == 1
        assert detail_worker.run_once() == 1
        assert queue.get_queue_message_count(queue.queues["insert"].name) == 1
        assert persist_worker.run_once() == 1
        assert queue.get_queue_message_count(queue.queues["classify"].name) == 1

        with database.connection() as conn:
            first_row = conn.execute(
                """
                SELECT id, title, description, classification_status, last_seen_at, categoria_id, thumb_url
                FROM auction_items
                ORDER BY id ASC
                """
            ).fetchone()

        assert first_row is not None
        assert first_row["classification_status"] == "pending"
        assert "Playstation 2" in first_row["title"]
        assert "somente o console" in first_row["description"]
        assert first_row["categoria_id"] == TEST_CATEGORIA.id
        assert first_row["thumb_url"]
        first_seen = first_row["last_seen_at"]

        queue.purge_queue(queue.queues["classify"].name)
        pipeline.publish_front_pages(categoria=TEST_CATEGORIA, max_pages=1, full_scan=False)
        assert route_worker.run_once() == 1
        assert queue.get_queue_message_count(queue.queues["update"].name) == 1
        assert update_worker.run_once() == 1
        assert queue.get_queue_message_count(queue.queues["classify"].name) == 0

        with database.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, last_seen_at
                FROM auction_items
                ORDER BY id ASC
                """
            ).fetchall()

        assert len(rows) == 1
        assert rows[0]["id"] == first_row["id"]
        assert rows[0]["last_seen_at"] >= first_seen
    finally:
        for key, previous_value in previous_env.items():
            if previous_value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous_value
        subprocess.run(
            ["docker", "compose", "down", "-v"],
            cwd=project_root,
            check=True,
            env=compose_env,
        )
