from __future__ import annotations

from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.entities import AuctionItemRecord, AuctionItemUpsert, ClassificationStatus


class AuctionItemRepository:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def upsert(self, item: AuctionItemUpsert) -> AuctionItemRecord:
        query = """
            INSERT INTO auction_items (
                source,
                auction_id,
                item_id,
                url,
                title,
                description,
                price,
                bid_count,
                auction_date,
                auction_time,
                state,
                auctioneer_name,
                categoria_id,
                thumb_url,
                gallery_urls,
                content_hash,
                created_at,
                updated_at,
                last_seen_at,
                category,
                subcategory,
                attributes_json,
                classification_status
            ) VALUES (
                %(source)s,
                %(auction_id)s,
                %(item_id)s,
                %(url)s,
                %(title)s,
                %(description)s,
                %(price)s,
                %(bid_count)s,
                %(auction_date)s,
                %(auction_time)s,
                %(state)s,
                %(auctioneer_name)s,
                %(categoria_id)s,
                %(thumb_url)s,
                %(gallery_urls)s,
                %(content_hash)s,
                %(observed_at)s,
                %(observed_at)s,
                %(observed_at)s,
                %(category)s,
                %(subcategory)s,
                %(attributes_json)s,
                %(classification_status)s
            )
            ON CONFLICT (source, auction_id, item_id) DO UPDATE
            SET
                url = EXCLUDED.url,
                title = EXCLUDED.title,
                description = COALESCE(EXCLUDED.description, auction_items.description),
                price = EXCLUDED.price,
                bid_count = EXCLUDED.bid_count,
                auction_date = EXCLUDED.auction_date,
                auction_time = EXCLUDED.auction_time,
                state = EXCLUDED.state,
                auctioneer_name = EXCLUDED.auctioneer_name,
                categoria_id = COALESCE(EXCLUDED.categoria_id, auction_items.categoria_id),
                thumb_url = COALESCE(EXCLUDED.thumb_url, auction_items.thumb_url),
                gallery_urls = CASE
                    WHEN COALESCE(array_length(EXCLUDED.gallery_urls, 1), 0) > 0
                    THEN EXCLUDED.gallery_urls
                    ELSE auction_items.gallery_urls
                END,
                content_hash = COALESCE(EXCLUDED.content_hash, auction_items.content_hash),
                updated_at = CASE
                    WHEN auction_items.url IS DISTINCT FROM EXCLUDED.url
                        OR auction_items.title IS DISTINCT FROM EXCLUDED.title
                        OR auction_items.description IS DISTINCT FROM COALESCE(EXCLUDED.description, auction_items.description)
                        OR auction_items.price IS DISTINCT FROM EXCLUDED.price
                        OR auction_items.bid_count IS DISTINCT FROM EXCLUDED.bid_count
                        OR auction_items.auction_date IS DISTINCT FROM EXCLUDED.auction_date
                        OR auction_items.auction_time IS DISTINCT FROM EXCLUDED.auction_time
                        OR auction_items.state IS DISTINCT FROM EXCLUDED.state
                        OR auction_items.auctioneer_name IS DISTINCT FROM EXCLUDED.auctioneer_name
                        OR auction_items.categoria_id IS DISTINCT FROM COALESCE(EXCLUDED.categoria_id, auction_items.categoria_id)
                        OR auction_items.thumb_url IS DISTINCT FROM COALESCE(EXCLUDED.thumb_url, auction_items.thumb_url)
                        OR auction_items.gallery_urls IS DISTINCT FROM CASE
                            WHEN COALESCE(array_length(EXCLUDED.gallery_urls, 1), 0) > 0
                            THEN EXCLUDED.gallery_urls
                            ELSE auction_items.gallery_urls
                        END
                        OR auction_items.content_hash IS DISTINCT FROM COALESCE(EXCLUDED.content_hash, auction_items.content_hash)
                    THEN EXCLUDED.updated_at
                    ELSE auction_items.updated_at
                END,
                last_seen_at = EXCLUDED.last_seen_at,
                category = COALESCE(auction_items.category, EXCLUDED.category),
                subcategory = COALESCE(auction_items.subcategory, EXCLUDED.subcategory),
                attributes_json = COALESCE(auction_items.attributes_json, EXCLUDED.attributes_json)
            RETURNING *
        """
        params = item.model_dump(mode="python")
        if params["attributes_json"] is not None:
            params["attributes_json"] = Jsonb(params["attributes_json"])
        params["gallery_urls"] = params["gallery_urls"] or []
        params["classification_status"] = item.classification_status.value
        row = self.conn.execute(query, params).fetchone()
        if row is None:
            raise RuntimeError("failed to upsert auction item")
        return self._to_entity(row)

    def get_by_id(self, item_db_id: int) -> AuctionItemRecord | None:
        row = self.conn.execute(
            """
            SELECT *
            FROM auction_items
            WHERE id = %s
            """,
            (item_db_id,),
        ).fetchone()
        return self._to_entity(row) if row else None

    def get_by_natural_key(
        self,
        *,
        source: str,
        auction_id: str,
        item_id: str,
    ) -> AuctionItemRecord | None:
        row = self.conn.execute(
            """
            SELECT *
            FROM auction_items
            WHERE source = %s AND auction_id = %s AND item_id = %s
            """,
            (source, auction_id, item_id),
        ).fetchone()
        return self._to_entity(row) if row else None

    def update_classification_status(
        self,
        *,
        item_db_id: int,
        status: ClassificationStatus,
        updated_at: Any,
        error_code: str | None = None,
        error_message: str | None = None,
        error_context: dict[str, Any] | None = None,
        attempted_at: Any | None = None,
    ) -> AuctionItemRecord:
        row = self.conn.execute(
            """
            UPDATE auction_items
            SET classification_status = %s,
                classification_error_code = %s,
                classification_error_message = %s,
                classification_error_context = %s,
                classification_attempted_at = COALESCE(%s, classification_attempted_at),
                classification_attempts = classification_attempts + 1,
                updated_at = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                status.value,
                error_code,
                error_message,
                Jsonb(error_context) if error_context is not None else None,
                attempted_at,
                updated_at,
                item_db_id,
            ),
        ).fetchone()
        if row is None:
            raise RuntimeError("failed to update classification status")
        return self._to_entity(row)

    def update_classification_result(
        self,
        *,
        item_db_id: int,
        category: str,
        subcategory: str,
        attributes_json: dict[str, Any],
        status: ClassificationStatus,
        updated_at: Any,
    ) -> AuctionItemRecord:
        row = self.conn.execute(
            """
            UPDATE auction_items
            SET category = %s,
                subcategory = %s,
                attributes_json = %s,
                classification_error_code = NULL,
                classification_error_message = NULL,
                classification_error_context = NULL,
                classification_attempted_at = %s,
                classification_attempts = classification_attempts + 1,
                classification_status = %s,
                updated_at = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                category,
                subcategory,
                Jsonb(attributes_json),
                updated_at,
                status.value,
                updated_at,
                item_db_id,
            ),
        ).fetchone()
        if row is None:
            raise RuntimeError("failed to update classification result")
        return self._to_entity(row)

    @staticmethod
    def _to_entity(row: dict[str, Any]) -> AuctionItemRecord:
        return AuctionItemRecord.model_validate(row)


class AuctionItemPriceHistoryRepository:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def insert(self, auction_item_id: int, price: Any, bid_count: Any, observed_at: Any) -> None:
        self.conn.execute(
            """
            INSERT INTO auction_item_price_history (
                auction_item_id,
                price,
                bid_count,
                observed_at
            ) VALUES (%s, %s, %s, %s)
            """,
            (auction_item_id, price, bid_count, observed_at),
        )
