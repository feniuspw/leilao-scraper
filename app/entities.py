from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ClassificationStatus(str, Enum):
    PENDING = "pending"
    CLASSIFIED = "classified"
    ERROR = "error"


class AuctionItemUpsert(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str
    auction_id: str
    item_id: str
    url: str
    title: str
    description: Optional[str] = None
    price: Decimal
    bid_count: Optional[int] = None
    auction_date: date
    auction_time: str
    state: str
    auctioneer_name: str
    categoria_id: Optional[int] = None
    thumb_url: Optional[str] = None
    gallery_urls: list[str] = Field(default_factory=list)
    content_hash: Optional[str] = None
    observed_at: datetime
    category: Optional[str] = None
    subcategory: Optional[str] = None
    attributes_json: Optional[dict[str, Any]] = None
    classification_error_code: Optional[str] = None
    classification_error_message: Optional[str] = None
    classification_error_context: Optional[dict[str, Any]] = None
    classification_status: ClassificationStatus = ClassificationStatus.PENDING


class DiscoveredItemMessage(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str
    auction_id: str
    item_id: str
    url: str
    title: str
    price: Decimal
    bid_count: Optional[int] = None
    auction_date: date
    auction_time: str
    state: str
    auctioneer_name: str
    segmento: str
    categoria_nome: str
    categoria_id: int
    thumb_url: Optional[str] = None
    observed_at: datetime

    def to_upsert(
        self,
        *,
        description: Optional[str] = None,
        gallery_urls: list[str] | None = None,
        content_hash: Optional[str] = None,
    ) -> "AuctionItemUpsert":
        return AuctionItemUpsert(
            source=self.source,
            auction_id=self.auction_id,
            item_id=self.item_id,
            url=self.url,
            title=self.title,
            description=description,
            price=self.price,
            bid_count=self.bid_count,
            auction_date=self.auction_date,
            auction_time=self.auction_time,
            state=self.state,
            auctioneer_name=self.auctioneer_name,
            categoria_id=self.categoria_id,
            thumb_url=self.thumb_url,
            gallery_urls=list(gallery_urls or []),
            content_hash=content_hash,
            observed_at=self.observed_at,
        )


class PersistItemMessage(DiscoveredItemMessage):
    description: Optional[str] = None


class InsertItemMessage(PersistItemMessage):
    gallery_urls: list[str] = Field(default_factory=list)


class AuctionItemRecord(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: int
    source: str
    auction_id: str
    item_id: str
    url: str
    title: str
    description: Optional[str] = None
    price: Decimal
    bid_count: Optional[int] = None
    auction_date: date
    auction_time: str
    state: str
    auctioneer_name: str
    categoria_id: Optional[int] = None
    thumb_url: Optional[str] = None
    gallery_urls: list[str] = Field(default_factory=list)
    content_hash: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime
    category: Optional[str] = None
    subcategory: Optional[str] = None
    attributes_json: Optional[dict[str, Any]] = None
    classification_error_code: Optional[str] = None
    classification_error_message: Optional[str] = None
    classification_error_context: Optional[dict[str, Any]] = None
    classification_attempted_at: Optional[datetime] = None
    classification_attempts: int = 0
    classification_status: ClassificationStatus


class ClassificationQueueMessage(BaseModel):
    item_db_id: int


class ClassificationBatchInput(BaseModel):
    item_db_id: int
    title: str
    description: Optional[str] = None


class ClassificationResult(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: Literal["classified", "error"]
    category: Optional[str] = None
    subcategory: Optional[str] = None
    attributes_json: dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    reason: str


class ClassificationBatchResult(ClassificationResult):
    item_db_id: int
