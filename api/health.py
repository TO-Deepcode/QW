"""Health check endpoint."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from src.config import get_settings
from src.logging_setup import setup_logging
from src.security import allow_cors, json_response

settings = get_settings()
logger = setup_logging(settings.log_level)


def _get_header(request: Any, name: str) -> str | None:
    headers = getattr(request, "headers", {})
    if hasattr(headers, "get"):
        return headers.get(name)
    if isinstance(headers, dict):
        return headers.get(name)
    return None


async def handler(request: Any) -> dict:
    origin = _get_header(request, "origin")
    cors_headers = allow_cors(origin, settings)
    payload = {
        "status": "ok",
        "time": datetime.now(timezone.utc).isoformat(),
        "version": settings.version,
    }
    logger.info("health", **payload)
    return json_response(payload, status=200, headers=cors_headers)

