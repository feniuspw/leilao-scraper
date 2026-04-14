from __future__ import annotations

from fastapi import FastAPI, Response

from app.db import get_connection
from app.entities import AuctionItemUpsert
from app.observability import HealthSnapshotService, HeartbeatService, get_logger
from app.services.ingest import IngestAuctionItemService


app = FastAPI(title="Leilao Scraper")
logger = get_logger("api")


@app.get("/health")
def health(response: Response) -> dict[str, object]:
    status_code, payload = HealthSnapshotService().snapshot()
    response.status_code = status_code
    with get_connection() as conn:
        heartbeat = HeartbeatService(conn)
        if status_code == 200:
            heartbeat.mark_success(service_name="api.health", component_type="api", metadata={"http_status": status_code})
        else:
            heartbeat.mark_error(
                service_name="api.health",
                component_type="api",
                error_code="healthcheck_failed",
                error_message="health endpoint returned failure",
                metadata={"http_status": status_code},
            )
        conn.commit()
    logger.info(
        "health_check",
        "health endpoint evaluated",
        http_status=status_code,
        overall_status=payload["status"],
    )
    return payload


@app.post("/items")
def create_or_update_item(payload: AuctionItemUpsert) -> dict[str, int]:
    with get_connection() as conn:
        service = IngestAuctionItemService(conn)
        item = service.ingest(payload)
    logger.info(
        "ingest_http_item",
        "item created or updated via api",
        item_db_id=item.id,
        auction_id=item.auction_id,
        item_id=item.item_id,
    )
    return {"id": item.id}
