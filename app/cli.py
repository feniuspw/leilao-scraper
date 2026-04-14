from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence, TextIO

from app.db import PostgresDatabase
from app.observability import HealthSnapshotService, HeartbeatService, configure_logging
from app.queue import RabbitMQClient
from app.repositories.categorias import CategoriasRepository
from app.services.pipeline import DiscoveryPipeline
from app.workers import ClassificationWorker, DetailWorker, PersistWorker, RouteWorker, UpdateWorker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LeiloesBR listing scraper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    queue_front = subparsers.add_parser("queue-front-pages", help="Fetch listing items and publish them to the discovered queue")
    queue_front.add_argument("--all", action="store_true")
    queue_front.add_argument("--slug")
    queue_front.add_argument("--max-pages", type=int, default=4)
    queue_front.add_argument("--full-scan", action="store_true")

    queue_new = subparsers.add_parser("queue-new-auctions", help="Fetch new-auctions listing items and publish them to the discovered queue")
    queue_new.add_argument("--all", action="store_true")
    queue_new.add_argument("--slug")

    init_db = subparsers.add_parser("init-db", help="Apply the local schema.sql to Postgres")
    init_db.add_argument("--schema", default="schema.sql")

    import_categorias = subparsers.add_parser("import-categorias", help="Import categories from categories.json")
    import_categorias.add_argument("--file", default="categories.json")

    list_categorias = subparsers.add_parser("list-categorias", help="List categories from database")
    list_categorias.add_argument("--segmento")

    toggle_categorias = subparsers.add_parser("toggle-categoria", help="Enable or disable one category by slug")
    toggle_categorias.add_argument("--slug", required=True)
    toggle_group = toggle_categorias.add_mutually_exclusive_group(required=True)
    toggle_group.add_argument("--enable", action="store_true")
    toggle_group.add_argument("--disable", action="store_true")

    detail_worker = subparsers.add_parser("detail-worker", help="Drain the route queue")
    detail_worker.add_argument("--limit", type=int, default=None)

    route_worker = subparsers.add_parser("route-worker", help="Route discovered items to update or insert/detail")
    route_worker.add_argument("--limit", type=int, default=None)

    update_worker = subparsers.add_parser("update-worker", help="Drain the update queue")
    update_worker.add_argument("--limit", type=int, default=None)

    persist_worker = subparsers.add_parser("persist-worker", help="Drain the insert queue")
    persist_worker.add_argument("--limit", type=int, default=None)

    classify_worker = subparsers.add_parser("classify-worker", help="Drain the classify queue")
    classify_worker.add_argument("--limit", type=int, default=None)
    classify_worker.add_argument("--batch-size", type=int, default=1)

    subparsers.add_parser("queue-stats", help="Print queue sizes for operational inspection")
    subparsers.add_parser("heartbeat-status", help="Print persisted heartbeat statuses")
    subparsers.add_parser("health-snapshot", help="Print the same health payload used by /health")

    requeue_dlq = subparsers.add_parser("requeue-dlq", help="Move messages from a DLQ back to its main queue")
    requeue_dlq.add_argument("--queue", choices=("discovered", "persist", "classify"), required=True)
    requeue_dlq.add_argument("--limit", type=int, default=None)

    return parser


def _get_categoria_by_slug(database: PostgresDatabase, slug: str):
    with database.connection() as conn:
        categoria = CategoriasRepository(conn).get_by_slug(slug)
    if categoria is None:
        raise SystemExit(f"categoria not found for slug={slug}")
    return categoria


def _validate_selector(args: argparse.Namespace) -> None:
    if bool(args.all) == bool(args.slug):
        raise SystemExit("use exactly one of --all or --slug")


def main(argv: Sequence[str] | None = None, *, stdout: TextIO | None = None) -> int:
    configure_logging()
    out = stdout or sys.stdout
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "init-db":
        PostgresDatabase().apply_schema(args.schema)
        print(json.dumps({"schema_applied": args.schema}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "import-categorias":
        with PostgresDatabase().connection() as conn:
            imported = CategoriasRepository(conn).upsert_from_json(args.file)
            conn.commit()
        print(json.dumps({"imported": imported, "file": args.file}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "list-categorias":
        with PostgresDatabase().connection() as conn:
            categorias = CategoriasRepository(conn).list_all(segmento=args.segmento)
        print(
            json.dumps(
                [
                    {
                        "id": categoria.id,
                        "segmento": categoria.segmento,
                        "nome": categoria.nome,
                        "slug": categoria.slug,
                        "tp_hex": categoria.tp_hex,
                        "enabled": categoria.enabled,
                        "priority": categoria.priority,
                    }
                    for categoria in categorias
                ],
                ensure_ascii=False,
                indent=2,
            ),
            file=out,
        )
        return 0

    if args.command == "toggle-categoria":
        with PostgresDatabase().connection() as conn:
            changed = CategoriasRepository(conn).set_enabled(args.slug, args.enable)
            conn.commit()
        print(json.dumps({"slug": args.slug, "enabled": args.enable, "updated": changed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "queue-front-pages":
        _validate_selector(args)
        pipeline = DiscoveryPipeline()
        if args.all:
            results = pipeline.publish_front_pages_all(max_pages=args.max_pages, full_scan=args.full_scan)
            print(
                json.dumps(
                    {
                        "processed_categorias": len(results),
                        "published_items": sum(len(result.items) for result in results),
                        "pages_fetched": sum(result.pages_fetched for result in results),
                        "queue": RabbitMQClient().queues["discovered"].name,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=out,
            )
            return 0
        categoria = _get_categoria_by_slug(PostgresDatabase(), args.slug)
        result = pipeline.publish_front_pages(categoria=categoria, max_pages=args.max_pages, full_scan=args.full_scan)
        print(
            json.dumps(
                {
                    "categoria_slug": categoria.slug,
                    "published_items": len(result.items),
                    "pages_fetched": result.pages_fetched,
                    "queue": RabbitMQClient().queues["discovered"].name,
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=out,
        )
        return 0

    if args.command == "queue-new-auctions":
        _validate_selector(args)
        pipeline = DiscoveryPipeline()
        if args.all:
            results = pipeline.publish_new_auctions_all()
            print(
                json.dumps(
                    {
                        "processed_categorias": len(results),
                        "published_items": sum(len(result.items) for result in results),
                        "pages_fetched": sum(result.pages_fetched for result in results),
                        "queue": RabbitMQClient().queues["discovered"].name,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=out,
            )
            return 0
        categoria = _get_categoria_by_slug(PostgresDatabase(), args.slug)
        result = pipeline.publish_new_auctions(categoria=categoria)
        print(
            json.dumps(
                {
                    "categoria_slug": categoria.slug,
                    "published_items": len(result.items),
                    "pages_fetched": result.pages_fetched,
                    "queue": RabbitMQClient().queues["discovered"].name,
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=out,
        )
        return 0

    if args.command == "detail-worker":
        processed = DetailWorker().run_once(limit=args.limit)
        print(json.dumps({"processed_messages": processed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "route-worker":
        processed = RouteWorker().run_once(limit=args.limit)
        print(json.dumps({"processed_messages": processed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "update-worker":
        processed = UpdateWorker().run_once(limit=args.limit)
        print(json.dumps({"processed_messages": processed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "persist-worker":
        processed = PersistWorker().run_once(limit=args.limit)
        print(json.dumps({"processed_messages": processed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "classify-worker":
        processed = ClassificationWorker().run_once(limit=args.limit, batch_size=args.batch_size)
        print(json.dumps({"processed_messages": processed}, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "queue-stats":
        queue = RabbitMQClient()
        payload = {name: queue.get_queue_message_count(definition.name) for name, definition in queue.queues.items()}
        payload.update({f"{name}_dlq": queue.get_queue_message_count(definition.dlq_name) for name, definition in queue.queues.items()})
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=out)
        return 0

    if args.command == "heartbeat-status":
        with PostgresDatabase().connection() as conn:
            payload = HeartbeatService(conn).list_statuses()
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str), file=out)
        return 0

    if args.command == "health-snapshot":
        status_code, payload = HealthSnapshotService().snapshot()
        print(json.dumps({"http_status": status_code, **payload}, ensure_ascii=False, indent=2, default=str), file=out)
        return 0

    if args.command == "requeue-dlq":
        queue = RabbitMQClient()
        definition = queue.queues[args.queue]
        requeued = queue.requeue_dlq(definition.name, limit=args.limit)
        print(json.dumps({"requeued_messages": requeued, "from": definition.dlq_name, "to": definition.name}, ensure_ascii=False, indent=2), file=out)
        return 0

    raise SystemExit(f"unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
