from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urlunparse

from dateutil import parser as dt_parser

_whitespace_re = re.compile(r"\s+")


def normalize_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    cleaned = _whitespace_re.sub(" ", value.strip())
    return cleaned


def normalize_title(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    cleaned = normalize_text(value)
    if cleaned:
        cleaned = cleaned.rstrip("- |")
    return cleaned


def parse_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = dt_parser.parse(value)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url)
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    canonical = parsed._replace(netloc=netloc, fragment="", query=parsed.query)
    return urlunparse(canonical)


__all__ = [
    "canonicalize_url",
    "normalize_text",
    "normalize_title",
    "parse_datetime",
    "utc_now",
]

