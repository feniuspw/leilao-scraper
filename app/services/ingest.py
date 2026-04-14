from __future__ import annotations

from psycopg import Connection

from app.entities import AuctionItemRecord, AuctionItemUpsert
from app.repositories.auction_items import (
    AuctionItemPriceHistoryRepository,
    AuctionItemRepository,
)


class IngestAuctionItemService:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        self.items = AuctionItemRepository(conn)
        self.price_history = AuctionItemPriceHistoryRepository(conn)

    def ingest(self, item: AuctionItemUpsert) -> AuctionItemRecord:
        auction_item = self.items.upsert(item)
        self.price_history.insert(
            auction_item_id=auction_item.id,
            price=auction_item.price,
            bid_count=auction_item.bid_count,
            observed_at=item.observed_at,
        )
        self.conn.commit()
        return auction_item
