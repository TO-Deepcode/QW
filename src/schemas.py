from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, HttpUrl


class MarketFetchRequest(BaseModel):
    exchanges: List[Literal["bybit", "binance", "cmc"]]
    symbols: List[str]
    granularity: Literal["1m", "5m", "15m", "1h", "4h", "1d"]
    limit: int = Field(default=200, ge=1, le=500)


class MarketCandle(BaseModel):
    open_time: datetime
    close_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class MarketSnapshot(BaseModel):
    source: str
    symbol: str
    timeframe: str
    from_time: datetime
    to_time: datetime
    candles: List[MarketCandle]
    last_price: Optional[float]
    change_24h: Optional[float]
    fetched_at: datetime
    origin: str = "market.fetch"
    schema_version: str = "1.0"


class NewsFetchRequest(BaseModel):
    sources: List[str]
    since: Optional[datetime] = None
    max_per_source: int = Field(default=50, ge=1, le=200)


class NewsItem(BaseModel):
    id: str
    source: str
    url: HttpUrl
    title: str
    summary: Optional[str] = None
    published_at: Optional[datetime] = None
    fetched_at: datetime
    content_text: Optional[str] = None
    language: Optional[str] = None
    hash: str
    score_hint: Optional[float] = None
    origin: str = "news.fetch"
    schema_version: str = "1.0"


class AnalyzeNewsRequest(BaseModel):
    items: List[NewsItem]
    confirm_window_minutes: int = Field(default=180, ge=15, le=720)
    similarity_threshold: float = Field(default=0.82, ge=0.0, le=1.0)


class NewsClusterLink(BaseModel):
    source: str
    url: HttpUrl
    title: str


class NewsCluster(BaseModel):
    cluster_id: str
    canonical_title: str
    summary: Optional[str]
    score: float
    source_count: int
    entities: List[str]
    sentiment_hint: Optional[str]
    first_seen: datetime
    last_seen: datetime
    links: List[NewsClusterLink]
    origin: str = "news.analyze"
    schema_version: str = "1.0"


class StoreListResponseItem(BaseModel):
    key: str
    created_at: datetime
    ttl_days: Optional[int]


def build_openapi_schema() -> Dict[str, Dict]:
    """Produce a minimal OpenAPI-style schema for GPT Action integration."""

    return {
        "components": {
            "schemas": {
                "MarketFetchRequest": MarketFetchRequest.model_json_schema(),
                "MarketSnapshot": MarketSnapshot.model_json_schema(),
                "NewsFetchRequest": NewsFetchRequest.model_json_schema(),
                "NewsItem": NewsItem.model_json_schema(),
                "AnalyzeNewsRequest": AnalyzeNewsRequest.model_json_schema(),
                "NewsCluster": NewsCluster.model_json_schema(),
            }
        }
    }


__all__ = [
    "AnalyzeNewsRequest",
    "MarketCandle",
    "MarketFetchRequest",
    "MarketSnapshot",
    "NewsCluster",
    "NewsClusterLink",
    "NewsFetchRequest",
    "NewsItem",
    "StoreListResponseItem",
    "build_openapi_schema",
]

