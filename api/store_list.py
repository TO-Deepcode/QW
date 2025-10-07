"""Debug endpoint for listing stored JSON keys."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.logging_setup import bind_request_context, log_response, setup_logging
from src.schemas import StoreListResponseItem
from src.security import allow_cors, error_response, json_response
from src.storage import get_storage

settings = get_settings()
logger = setup_logging(settings.log_level)


def _query_params(request: Any) -> Dict[str, str]:
    if hasattr(request, "query_params"):
        params = getattr(request, "query_params")
        if hasattr(params, "items"):
            return {str(k): str(v) for k, v in params.items()}
    if hasattr(request, "args"):
        args = getattr(request, "args")
        if hasattr(args, "items"):
            return {str(k): str(v) for k, v in args.items()}
    url = getattr(request, "url", None)
    if url:
        parsed = urlparse(str(url))
        return {k: v[-1] for k, v in parse_qs(parsed.query).items()}
    query = getattr(request, "query", "")
    if query:
        return {k: v[-1] for k, v in parse_qs(str(query)).items()}
    return {}


async def handler(request: Any) -> Dict[str, Any]:
    method = getattr(request, "method", "GET").upper()
    headers = getattr(request, "headers", {})
    origin = headers.get("origin") if hasattr(headers, "get") else None
    cors_headers = allow_cors(origin, settings)

    if method == "OPTIONS":
        return json_response({}, status=204, headers=cors_headers)
    if method != "GET":
        return error_response("Method not allowed", status=405, headers=cors_headers)

    params = _query_params(request)
    prefix = params.get("prefix", "")
    try:
        limit = int(params.get("limit", "100"))
    except ValueError:
        return error_response("limit must be numeric", status=422, headers=cors_headers)

    storage = get_storage(settings)
    records = await storage.list(prefix, limit)

    items = [
        StoreListResponseItem(key=item.key, created_at=item.created_at, ttl_days=item.ttl_days).model_dump()
        for item in records
    ]

    close = getattr(storage, "close", None)
    if callable(close):
        maybe = close()
        if asyncio.iscoroutine(maybe):
            await maybe

    bound_logger = bind_request_context(logger, request_id="store_list")
    log_response(bound_logger, status=200, listed=len(items))
    return json_response({"items": items}, headers=cors_headers)

