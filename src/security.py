from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Dict, Optional

from src.config import Settings


class SecurityError(Exception):
    """Raised when an auth or security requirement fails."""


class BadRequestError(Exception):
    """Raised when request parsing fails."""


@dataclass(slots=True)
class RequestContext:
    body: Dict[str, Any]
    raw_body: bytes
    headers: Dict[str, str]


JSON_CONTENT_TYPE = "application/json; charset=utf-8"


async def _maybe_await(value: Any) -> Any:
    if asyncio.iscoroutine(value):
        return await value
    if asyncio.isfuture(value):
        return await value
    return value


async def _read_body(request: Any) -> bytes:
    if hasattr(request, "body"):
        body_attr = request.body
        if callable(body_attr):
            body_value = body_attr()
            body_value = await _maybe_await(body_value)
        else:
            body_value = await _maybe_await(body_attr)
        if isinstance(body_value, (bytes, bytearray)):
            return bytes(body_value)
        if body_value is None:
            return b""
        if isinstance(body_value, str):
            return body_value.encode("utf-8")
    for candidate in ("get_body", "get_data", "data"):
        if hasattr(request, candidate):
            body_value = getattr(request, candidate)
            body_value = body_value() if callable(body_value) else body_value
            body_value = await _maybe_await(body_value)
            if isinstance(body_value, (bytes, bytearray)):
                return bytes(body_value)
            if isinstance(body_value, str):
                return body_value.encode("utf-8")
    return b""


def _normalize_headers(request: Any) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    raw_headers = getattr(request, "headers", {})
    if isinstance(raw_headers, dict):
        iterator = raw_headers.items()
    else:
        iterator = raw_headers  # type: ignore[assignment]
    for key, value in iterator:
        if value is None:
            continue
        headers[str(key).lower()] = str(value)
    return headers


async def parse_request(request: Any, settings: Settings, require_signature: bool = True) -> RequestContext:
    """Read request body, validate HMAC signature, and return parsed JSON."""

    headers = _normalize_headers(request)
    raw_body = await _read_body(request)

    if require_signature:
        provided_signature = headers.get("x-signature")
        _require_hmac(provided_signature, raw_body, settings.hmac_shared_secret)

    if raw_body:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise BadRequestError("Request body is not valid JSON") from exc
    else:
        payload = {}

    return RequestContext(body=payload, raw_body=raw_body, headers=headers)


def _require_hmac(signature_header: Optional[str], body: bytes, shared_secret: str) -> None:
    if not signature_header:
        raise SecurityError("Missing X-Signature header")
    expected = compute_signature(body, shared_secret)
    if not hmac.compare_digest(signature_header, expected):
        raise SecurityError("Invalid request signature")


def compute_signature(body: bytes, shared_secret: str) -> str:
    digest = hmac.new(shared_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return digest


def allow_cors(origin: Optional[str], settings: Settings) -> Dict[str, str]:
    if origin and origin in settings.allowed_origins:
        return {
            "access-control-allow-origin": origin,
            "access-control-allow-methods": "GET,POST,OPTIONS",
            "access-control-allow-headers": "content-type,x-signature",
        }
    return {}


def error_response(message: str, status: int = 400, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    payload = json.dumps({"error": message}).encode("utf-8")
    response_headers = {"content-type": JSON_CONTENT_TYPE, **(headers or {})}
    return {
        "status": status,
        "headers": response_headers,
        "body": payload.decode("utf-8"),
    }


def json_response(data: Any, status: int = 200, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    response_headers = {"content-type": JSON_CONTENT_TYPE, **(headers or {})}
    return {
        "status": status,
        "headers": response_headers,
        "body": json.dumps(data, ensure_ascii=False),
    }


__all__ = [
    "BadRequestError",
    "RequestContext",
    "SecurityError",
    "allow_cors",
    "compute_signature",
    "error_response",
    "json_response",
    "parse_request",
]

