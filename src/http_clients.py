from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

import httpx
from tenacity import AsyncRetrying, RetryError, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from src.config import Settings

USER_AGENT = "AWS-WEBse/0.1 (+https://your-domain; contact=ops@your-domain)"


class HTTPClientError(Exception):
    """Raised when an HTTP request fails after retries."""


class HttpClient:
    def __init__(self, settings: Settings):
        self._settings = settings
        default_headers = {"user-agent": USER_AGENT, "accept": "application/json, text/xml;q=0.9"}
        self._client = httpx.AsyncClient(
            timeout=settings.request_timeout_seconds,
            headers=default_headers,
            proxies=settings.http_proxy,
            follow_redirects=True,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        retrying = AsyncRetrying(
            reraise=True,
            retry=retry_if_exception_type((httpx.HTTPError,)),
            stop=stop_after_attempt(self._settings.request_retries),
            wait=wait_exponential_jitter(initial=1, max=10),
        )
        try:
            async for attempt in retrying:  # type: ignore[attr-defined]
                with attempt:
                    response = await self._client.request(method, url, **kwargs)
                    if response.status_code >= 500 or response.status_code in (429,):
                        response.raise_for_status()
                    return response
        except RetryError as exc:
            raise HTTPClientError(str(exc)) from exc

    async def get_json(self, url: str, params: Optional[Dict[str, Any]] = None, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        response = await self.request("GET", url, params=params, headers=headers)
        if "application/json" in response.headers.get("content-type", ""):
            return response.json()
        # Accept XML or other payloads by converting to dict when possible
        try:
            return json.loads(response.text)
        except json.JSONDecodeError:
            return {"raw": response.text}

    async def get_bytes(self, url: str, headers: Optional[Dict[str, str]] = None) -> bytes:
        response = await self.request("GET", url, headers=headers)
        return response.content

    async def post_json(self, url: str, payload: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        response = await self.request("POST", url, json=payload, headers=headers)
        return response.json()


@asynccontextmanager
async def get_http_client(settings: Settings):
    client = HttpClient(settings)
    try:
        yield client
    finally:
        await client.close()


__all__ = ["HTTPClientError", "HttpClient", "get_http_client"]

