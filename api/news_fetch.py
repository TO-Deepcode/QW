"""News aggregation endpoint leveraging RSS and HTML fallbacks."""

# Compliance banner: only public pages are fetched, robots.txt rules are honored,
# and the crawler maintains soft rate limits to avoid stressing target sites.

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
import urllib.robotparser

from bs4 import BeautifulSoup
from pydantic import ValidationError
import tldextract

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.dedupe import DedupeIndex, compute_content_hash
from src.extractors.html import GenericExtractor
from src.extractors.sites import CoinDeskExtractor, CoinTelegraphExtractor
from src.extractors.rss import fetch_rss
from src.logging_setup import bind_request_context, log_response, setup_logging
from src.normalization import canonicalize_url, normalize_text, normalize_title, parse_datetime, utc_now
from src.rate_limit import RateLimiter
from src.schemas import NewsFetchRequest, NewsItem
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

SOURCE_CONFIG: Dict[str, Dict[str, str]] = {
    "coindesk": {"rss": "https://www.coindesk.com/arc/outboundfeeds/rss/?output=xml", "extractor": "coindesk"},
    "theblock": {"rss": "https://www.theblock.co/rss.xml"},
    "blockworks": {"rss": "https://blockworks.co/feed"},
    "cointelegraph": {"rss": "https://cointelegraph.com/rss", "extractor": "cointelegraph"},
    "defiant": {"rss": "https://thedefiant.io/feed"},
    "dlnews": {"rss": "https://www.dlnews.com/feed/"},
    "protos": {"rss": "https://protos.com/feed/"},
    "decrypt": {"rss": "https://decrypt.co/feed"},
    "cryptopanic": {"rss": "https://cryptopanic.com/news/rss/"},
    "messari": {"rss": "https://messari.io/rss"},
    "glassnode": {"rss": "https://insights.glassnode.com/rss/"},
}

EXTRACTORS = {
    "coindesk": CoinDeskExtractor,
    "cointelegraph": CoinTelegraphExtractor,
}

ROBOTS_CACHE: Dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}
USER_AGENT = "AWS-WEBse/0.1"


def _domain_key(url: str) -> str:
    extracted = tldextract.extract(url)
    parts = [part for part in (extracted.domain, extracted.suffix) if part]
    return ".".join(parts) or urlparse(url).netloc


async def _load_robots(url: str, client) -> Optional[urllib.robotparser.RobotFileParser]:
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    if base in ROBOTS_CACHE:
        return ROBOTS_CACHE[base]
    robots_url = urljoin(base, "/robots.txt")
    try:
        content = await client.get_bytes(robots_url)
    except Exception:  # pragma: no cover - network failure fallback
        ROBOTS_CACHE[base] = None
        return None
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(content.decode("utf-8", errors="ignore").splitlines())
    ROBOTS_CACHE[base] = parser
    return parser


async def _allowed(url: str, client) -> bool:
    parser = await _load_robots(url, client)
    if parser is None:
        return True
    return parser.can_fetch(USER_AGENT, url)


def _select_extractor(source: str):
    extractor_cls = EXTRACTORS.get(source)
    if extractor_cls:
        return extractor_cls()
    return GenericExtractor()


async def _fetch_article_body(url: str, source: str, client, limiter: RateLimiter):
    await limiter.acquire(_domain_key(url))
    html = await client.get_bytes(url)
    extractor = _select_extractor(source)
    soup = BeautifulSoup(html, "html.parser")
    content = extractor.extract(soup)
    title = normalize_title(content.title)
    summary = normalize_text(content.summary)
    published = parse_datetime(content.published_at)
    body = normalize_text(content.body_text)
    return title, summary, body, published


async def _collect_source(
    source: str,
    config: Dict[str, str],
    request_model: NewsFetchRequest,
    client,
    limiter: RateLimiter,
    storage: Storage,
    dedupe: DedupeIndex,
) -> List[NewsItem]:
    rss_url = config.get("rss")
    items: List[NewsItem] = []
    if not rss_url:
        return items
    if not await _allowed(rss_url, client):
        logger.warning("robots.disallow", source=source, url=rss_url)
        return items
    await limiter.acquire(_domain_key(rss_url))
    rss_entries = await fetch_rss(rss_url, client)
    since = request_model.since
    count = 0
    for entry in rss_entries:
        if request_model.max_per_source and count >= request_model.max_per_source:
            break
        link = canonicalize_url(entry.link)
        if since:
            published = parse_datetime(entry.published)
            if published and published < since:
                continue
        else:
            published = parse_datetime(entry.published)
        title = normalize_title(entry.title) or entry.title
        summary = normalize_text(entry.summary)
        fetched_at = utc_now()
        article_title, article_summary, body, published_override = await _maybe_fetch_article(
            link, source, client, limiter
        )
        final_title = article_title or title
        final_summary = article_summary or summary
        final_published = published_override or published or fetched_at
        content_text = body
        if not final_title:
            final_title = title
        content_hash = compute_content_hash(link, final_title, content_text or "")
        similar = dedupe.is_title_similar(final_title, 0.9)
        if dedupe.seen(content_hash):
            continue
        dedupe.add(content_hash, final_title)
        news_item = NewsItem(
            id=str(uuid.uuid4()),
            source=source,
            url=link,
            title=final_title,
            summary=final_summary,
            published_at=final_published,
            fetched_at=fetched_at,
            content_text=content_text,
            language="en",
            hash=content_hash,
            score_hint=similar[1] if similar else None,
        )
        await _persist_news_item(news_item, storage)
        items.append(news_item)
        count += 1
    return items


async def _maybe_fetch_article(url: str, source: str, client, limiter: RateLimiter):
    try:
        if not await _allowed(url, client):
            return None, None, None, None
        return await _fetch_article_body(url, source, client, limiter)
    except Exception as exc:  # pragma: no cover - network fallthrough
        logger.warning("article.fetch.failed", source=source, url=url, error=str(exc))
        return None, None, None, None


async def _persist_news_item(item: NewsItem, storage: Storage) -> None:
    date_key = item.fetched_at.strftime("%Y%m%d")
    key = f"news/raw/{item.source}/{date_key}/{item.id}.json"
    payload = item.model_dump(mode="json")
    payload.update({"created_at": item.fetched_at.isoformat(), "ttl_days": 14})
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
        request_model = NewsFetchRequest.model_validate(context.body)
    except ValidationError as exc:
        return error_response(str(exc), status=422, headers=cors_headers)

    bound_logger = bind_request_context(logger, request_id=context.headers.get("x-request-id", "news"))

    storage = get_storage(settings)
    limiter = RateLimiter(rate_per_second=0.5)
    dedupe = DedupeIndex()

    async with get_http_client(settings) as client:
        tasks = []
        task_sources = []
        for source in request_model.sources:
            config = SOURCE_CONFIG.get(source)
            if not config:
                bound_logger.warning("news.fetch.unknown_source", source=source)
                continue
            tasks.append(
                _collect_source(source, config, request_model, client, limiter, storage, dedupe)
            )
            task_sources.append(source)
        results = await asyncio.gather(*tasks, return_exceptions=True) if tasks else []

    items: List[NewsItem] = []
    for source, result in zip(task_sources, results):
        if isinstance(result, Exception):
            bound_logger.error("news.fetch.error", source=source, error=str(result))
            continue
        items.extend(result)

    close = getattr(storage, "close", None)
    if callable(close):
        maybe = close()
        if asyncio.iscoroutine(maybe):
            await maybe

    response_payload = {"items": [item.model_dump(mode="json") for item in items]}
    log_response(bound_logger, status=200, item_count=len(items))
    return json_response(response_payload, headers=cors_headers)
