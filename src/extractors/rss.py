from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import feedparser

from src.http_clients import HttpClient
from src.normalization import normalize_text, parse_datetime


@dataclass(slots=True)
class RSSItem:
    title: str
    link: str
    summary: Optional[str]
    published: Optional[str]


async def fetch_rss(url: str, client: HttpClient) -> List[RSSItem]:
    raw = await client.get_bytes(url)
    parsed = feedparser.parse(raw)
    items: List[RSSItem] = []
    for entry in parsed.entries:
        items.append(
            RSSItem(
                title=normalize_text(entry.get("title")) or "",
                link=entry.get("link", ""),
                summary=normalize_text(entry.get("summary")),
                published=entry.get("published") or entry.get("updated"),
            )
        )
    return items


__all__ = ["RSSItem", "fetch_rss"]

