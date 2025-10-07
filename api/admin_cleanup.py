"""Administrative cleanup endpoint for rotating stored JSON blobs."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.logging_setup import bind_request_context, log_response, setup_logging
from src.security import (
    BadRequestError,
    SecurityError,
    allow_cors,
    error_response,
    json_response,
    parse_request,
)
from src.storage import cleanup_expired, get_storage

settings = get_settings()
logger = setup_logging(settings.log_level)


class CleanupRequest(BaseModel):
    dry_run: bool = False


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

    payload = context.body or {}
    try:
        request_model = CleanupRequest(**payload)
    except Exception as exc:
        return error_response(str(exc), status=422, headers=cors_headers)

    storage = get_storage(settings)
    removed: list[str] = []
    if request_model.dry_run:
        bound_logger = bind_request_context(logger, request_id="cleanup-dryrun")
        log_response(bound_logger, status=200, removed=0)
        return json_response({"removed": removed, "dry_run": True}, headers=cors_headers)

    removed = await cleanup_expired(storage)
    close = getattr(storage, "close", None)
    if callable(close):
        maybe = close()
        if asyncio.iscoroutine(maybe):
            await maybe

    bound_logger = bind_request_context(logger, request_id="cleanup")
    log_response(bound_logger, status=200, removed=len(removed))
    return json_response(
        {
            "removed": removed,
            "executed_at": datetime.now(timezone.utc).isoformat(),
        },
        headers=cors_headers,
    )

