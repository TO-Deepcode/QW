"""News confirmation and scoring endpoint."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.confirm import cluster_news
from src.logging_setup import bind_request_context, log_response, setup_logging
from src.schemas import AnalyzeNewsRequest, NewsCluster
from src.security import (
    BadRequestError,
    SecurityError,
    allow_cors,
    error_response,
    json_response,
    parse_request,
)
from src.storage import Storage, get_storage

settings = get_settings()
logger = setup_logging(settings.log_level)


async def _persist_cluster(cluster: NewsCluster, storage: Storage) -> None:
    date_key = cluster.first_seen.strftime("%Y%m%d")
    key = f"news/clustered/{date_key}/{cluster.cluster_id}.json"
    payload = cluster.model_dump(mode="json")
    payload.update({"created_at": cluster.first_seen.isoformat(), "ttl_days": 21})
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
        request_model = AnalyzeNewsRequest.model_validate(context.body)
    except ValidationError as exc:
        return error_response(str(exc), status=422, headers=cors_headers)

    bound_logger = bind_request_context(logger, request_id=context.headers.get("x-request-id", "confirm"))

    clusters = cluster_news(request_model.items, request_model.similarity_threshold, request_model.confirm_window_minutes)

    storage = get_storage(settings)
    for cluster in clusters:
        await _persist_cluster(cluster, storage)

    close = getattr(storage, "close", None)
    if callable(close):
        maybe = close()
        if asyncio.iscoroutine(maybe):
            await maybe

    response_payload = {"clusters": [cluster.model_dump(mode="json") for cluster in clusters]}
    log_response(bound_logger, status=200, cluster_count=len(clusters))
    return json_response(response_payload, headers=cors_headers)

