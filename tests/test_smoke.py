import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict

import pytest

os.environ.setdefault("HMAC_SHARED_SECRET", "testsecret")
os.environ.setdefault("ENV", "development")

from src.config import get_settings
from src.security import compute_signature
from src.schemas import MarketCandle, MarketSnapshot, NewsItem
from src.dedupe import compute_content_hash

get_settings.cache_clear()


class FakeRequest:
    def __init__(self, method: str, body: bytes = b"", headers: Dict[str, str] | None = None, url: str = "https://test.local/api") -> None:
        self.method = method
        self._body = body
        self.headers = headers or {}
        self.url = url

    async def body(self) -> bytes:
        return self._body


@pytest.mark.asyncio
async def test_health_handler() -> None:
    from api import health

    response = await health.handler(FakeRequest("GET"))
    assert response["status"] == 200
    assert "status" in json.loads(response["body"])


@pytest.mark.asyncio
async def test_market_fetch_handler(monkeypatch, tmp_path) -> None:
    from api import market_fetch

    now = datetime.now(timezone.utc)
    sample_snapshot = MarketSnapshot(
        source="bybit",
        symbol="BTCUSDT",
        timeframe="1h",
        from_time=now,
        to_time=now,
        candles=[
            MarketCandle(
                open_time=now,
                close_time=now,
                open=1.0,
                high=2.0,
                low=0.5,
                close=1.5,
                volume=10.0,
            )
        ],
        last_price=1.5,
        change_24h=2.0,
        fetched_at=now,
    )

    async def fake_fetch(*_args, **_kwargs):
        return sample_snapshot

    @asynccontextmanager
    async def fake_client(_settings):
        yield object()

    monkeypatch.setattr(market_fetch, "_fetch_bybit", fake_fetch)
    monkeypatch.setattr(market_fetch, "_fetch_binance", fake_fetch)
    monkeypatch.setattr(market_fetch, "_fetch_cmc", fake_fetch)
    monkeypatch.setattr(market_fetch, "get_http_client", fake_client)
    market_fetch.settings.local_blob_root = tmp_path

    payload = {
        "exchanges": ["bybit"],
        "symbols": ["BTCUSDT"],
        "granularity": "1h",
        "limit": 10,
    }
    body = json.dumps(payload).encode("utf-8")
    signature = compute_signature(body, os.environ["HMAC_SHARED_SECRET"])
    headers = {"x-signature": signature}
    request = FakeRequest("POST", body=body, headers=headers)

    response = await market_fetch.handler(request)
    assert response["status"] == 200
    data = json.loads(response["body"])
    assert data["snapshots"]


@pytest.mark.asyncio
async def test_news_fetch_handler(monkeypatch, tmp_path) -> None:
    from api import news_fetch

    now = datetime.now(timezone.utc)
    sample_item = NewsItem(
        id="demo",
        source="coindesk",
        url="https://example.com/article",
        title="Sample Title",
        summary="Sample Summary",
        published_at=now,
        fetched_at=now,
        content_text="Body",
        language="en",
        hash=compute_content_hash("https://example.com/article", "Sample Title", "Body"),
        score_hint=1.0,
    )

    async def fake_collect(*_args, **_kwargs):
        return [sample_item]

    @asynccontextmanager
    async def fake_client(_settings):
        yield object()

    monkeypatch.setattr(news_fetch, "_collect_source", fake_collect)
    monkeypatch.setattr(news_fetch, "get_http_client", fake_client)
    news_fetch.settings.local_blob_root = tmp_path

    payload = {
        "sources": ["coindesk"],
        "since": now.isoformat(),
        "max_per_source": 5,
    }
    body = json.dumps(payload).encode("utf-8")
    signature = compute_signature(body, os.environ["HMAC_SHARED_SECRET"])
    headers = {"x-signature": signature}
    request = FakeRequest("POST", body=body, headers=headers)

    response = await news_fetch.handler(request)
    assert response["status"] == 200
    data = json.loads(response["body"])
    assert data["items"]

