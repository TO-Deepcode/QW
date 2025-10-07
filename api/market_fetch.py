"""Market data fetch endpoint."""

# Compliance banner: only official exchange APIs are used with vendor policies
# respected; requests stay within documented rate limits and avoid credentialless
# scraping.

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.logging_setup import bind_request_context, log_response, setup_logging
from src.normalization import utc_now
from src.schemas import MarketCandle, MarketFetchRequest, MarketSnapshot
from src.security import (
    BadRequestError,
    SecurityError,
    allow_cors,
    error_response,
    json_response,
    parse_request,
)
from src.http_clients import get_http_client
from src.storage import Storage, get_storage

settings = get_settings()
logger = setup_logging(settings.log_level)

BYBIT_INTERVALS = {"1m": "1", "5m": "5", "15m": "15", "1h": "60", "4h": "240", "1d": "D"}
BINANCE_INTERVALS = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "4h", "1d": "1d"}


def _granularity_to_seconds(granularity: str) -> int:
    mapping = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
    return mapping[granularity]


def _split_symbol(symbol: str) -> Tuple[str, str]:
    for suffix in ("USDT", "USDC", "USD", "BTC", "ETH"):
        if symbol.upper().endswith(suffix):
            return symbol[: -len(suffix)] or symbol, suffix
    return symbol, "USD"


async def _fetch_bybit(symbol: str, granularity: str, limit: int, client) -> Optional[MarketSnapshot]:
    params = {"category": "linear", "symbol": symbol, "interval": BYBIT_INTERVALS[granularity], "limit": limit}
    kline = await client.get_json("https://api.bybit.com/v5/market/kline", params=params)
    data = kline.get("result", {}).get("list", [])
    delta = timedelta(seconds=_granularity_to_seconds(granularity))
    candles: List[MarketCandle] = []
    for row in reversed(data):
        open_time = datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc)
        open_price, high, low, close, volume = map(float, row[1:6])
        candles.append(
            MarketCandle(
                open_time=open_time,
                close_time=open_time + delta,
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=float(volume),
            )
        )
    ticker = await client.get_json(
        "https://api.bybit.com/v5/market/tickers",
        params={"category": "linear", "symbol": symbol},
    )
    result = ticker.get("result", {}).get("list", [{}])[0]
    last_price = float(result.get("lastPrice", candles[-1].close if candles else 0.0)) if candles else float(result.get("lastPrice", 0.0))
    change = float(result.get("price24hPcnt", 0.0)) * 100.0 if result.get("price24hPcnt") else None
    now = utc_now()
    if not candles:
        return None
    return MarketSnapshot(
        source="bybit",
        symbol=symbol,
        timeframe=granularity,
        from_time=candles[0].open_time,
        to_time=candles[-1].close_time,
        candles=candles,
        last_price=last_price,
        change_24h=change,
        fetched_at=now,
    )


async def _fetch_binance(symbol: str, granularity: str, limit: int, client) -> Optional[MarketSnapshot]:
    params = {"symbol": symbol.upper(), "interval": BINANCE_INTERVALS[granularity], "limit": limit}
    kline = await client.get_json("https://api.binance.com/api/v3/klines", params=params)
    candles: List[MarketCandle] = []
    for row in kline:
        open_time = datetime.fromtimestamp(int(row[0]) / 1000, tz=timezone.utc)
        candles.append(
            MarketCandle(
                open_time=open_time,
                close_time=datetime.fromtimestamp(int(row[6]) / 1000, tz=timezone.utc),
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
            )
        )
    ticker = await client.get_json("https://api.binance.com/api/v3/ticker/24hr", params={"symbol": symbol.upper()})
    now = utc_now()
    if not candles:
        return None
    return MarketSnapshot(
        source="binance",
        symbol=symbol.upper(),
        timeframe=granularity,
        from_time=candles[0].open_time,
        to_time=candles[-1].close_time,
        candles=candles,
        last_price=float(ticker.get("lastPrice", candles[-1].close)),
        change_24h=float(ticker.get("priceChangePercent", 0.0)),
        fetched_at=now,
    )


async def _fetch_cmc(symbol: str, granularity: str, limit: int, client, settings) -> Optional[MarketSnapshot]:
    if not settings.cmc_api_key:
        return None
    asset, quote = _split_symbol(symbol)
    headers = {"x-cmc_pro_api_key": settings.cmc_api_key}
    response = await client.get_json(
        "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest",
        params={"symbol": asset, "convert": quote},
        headers=headers,
    )
    data = response.get("data", {}).get(asset.upper())
    if isinstance(data, list):
        data = data[0]
    if not data:
        return None
    quote_data = data.get("quote", {}).get(quote.upper())
    price = float(quote_data.get("price")) if quote_data else None
    change = float(quote_data.get("percent_change_24h", 0.0)) if quote_data else None
    last_updated = quote_data.get("last_updated") if quote_data else data.get("last_updated")
    updated_dt = datetime.fromisoformat(last_updated.replace("Z", "+00:00")) if last_updated else utc_now()
    candle = MarketCandle(
        open_time=updated_dt - timedelta(seconds=_granularity_to_seconds(granularity)),
        close_time=updated_dt,
        open=price or 0.0,
        high=price or 0.0,
        low=price or 0.0,
        close=price or 0.0,
        volume=float(quote_data.get("volume_24h", 0.0)) if quote_data else 0.0,
    )
    return MarketSnapshot(
        source="cmc",
        symbol=f"{asset.upper()}{quote.upper()}",
        timeframe=granularity,
        from_time=candle.open_time,
        to_time=candle.close_time,
        candles=[candle],
        last_price=price,
        change_24h=change,
        fetched_at=utc_now(),
    )


async def _persist_snapshot(snapshot: MarketSnapshot, storage: Storage) -> None:
    key = f"market/{snapshot.source}/{snapshot.symbol}/{snapshot.fetched_at.strftime('%Y%m%d%H')}/snapshot.json"
    payload = snapshot.model_dump(mode="json")
    payload.update({"created_at": snapshot.fetched_at.isoformat(), "ttl_days": 7})
    await storage.put_json(key, payload)


async def handler(request: Any) -> Dict[str, Any]:
    method = getattr(request, "method", "POST").upper()
    headers = getattr(request, "headers", {})
    origin = headers.get("origin") if hasattr(headers, "get") else None
    cors_headers = allow_cors(origin, settings)

    if method == "OPTIONS":
        return json_response({}, status=204, headers=cors_headers)
    if method != "POST":
        return error_response("Method not allowed", status=405, headers=cors_headers)

    try:
        context = await parse_request(request, settings, require_signature=True)
    except SecurityError as exc:
        return error_response(str(exc), status=401, headers=cors_headers)
    except BadRequestError as exc:
        return error_response(str(exc), status=400, headers=cors_headers)

    try:
        request_model = MarketFetchRequest.model_validate(context.body)
    except ValidationError as exc:
        return error_response(str(exc), status=422, headers=cors_headers)

    bound_logger = bind_request_context(logger, request_id=context.headers.get("x-request-id", "market"))

    storage = get_storage(settings)
    snapshots: List[MarketSnapshot] = []
    async with get_http_client(settings) as client:
        coroutines: List[Any] = []
        contexts: List[Tuple[str, str]] = []
        for exchange in request_model.exchanges:
            for symbol in request_model.symbols:
                if exchange == "bybit":
                    coroutines.append(_fetch_bybit(symbol, request_model.granularity, request_model.limit, client))
                elif exchange == "binance":
                    coroutines.append(_fetch_binance(symbol, request_model.granularity, request_model.limit, client))
                elif exchange == "cmc":
                    coroutines.append(_fetch_cmc(symbol, request_model.granularity, request_model.limit, client, settings))
                else:
                    bound_logger.warning("market.fetch.unsupported", exchange=exchange)
                    continue
                contexts.append((exchange, symbol))
        results = await asyncio.gather(*coroutines, return_exceptions=True) if coroutines else []
    for (exchange, symbol), result in zip(contexts, results):
        if isinstance(result, Exception):
            bound_logger.error("market.fetch.error", exchange=exchange, symbol=symbol, error=str(result))
            continue
        if result:
            snapshots.append(result)
            await _persist_snapshot(result, storage)

    close = getattr(storage, "close", None)
    if callable(close):
        maybe = close()
        if asyncio.iscoroutine(maybe):
            await maybe

    response_payload = {"snapshots": [snap.model_dump(mode="json") for snap in snapshots]}
    log_response(bound_logger, status=200, snapshot_count=len(snapshots))
    return json_response(response_payload, headers=cors_headers)
