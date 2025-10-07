from __future__ import annotations

import asyncio
import ujson as json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from src.config import Settings


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class StoredObject:
    key: str
    created_at: str
    ttl_days: Optional[int]


class Storage(ABC):
    @abstractmethod
    async def put_json(self, key: str, data: Dict[str, Any]) -> None:
        ...

    @abstractmethod
    async def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        ...

    @abstractmethod
    async def list(self, prefix: str, limit: int = 100) -> List[StoredObject]:
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        ...


class LocalJSONStorage(Storage):
    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _full_path(self, key: str) -> Path:
        safe_key = key.lstrip("/")
        return self.base_path / safe_key

    async def put_json(self, key: str, data: Dict[str, Any]) -> None:
        target = self._full_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

        def _write() -> None:
            with open(target, "wb") as fh:
                fh.write(payload)

        await asyncio.to_thread(_write)

    async def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        target = self._full_path(key)
        if not target.exists():
            return None

        def _read() -> Dict[str, Any]:
            with open(target, "rb") as fh:
                return json.loads(fh.read().decode("utf-8"))

        return await asyncio.to_thread(_read)

    async def list(self, prefix: str, limit: int = 100) -> List[StoredObject]:
        safe_prefix = prefix.lstrip("/")
        root = self.base_path / safe_prefix
        results: List[StoredObject] = []
        if not root.exists():
            return results
        for path in sorted(root.rglob("*.json")):
            if len(results) >= limit:
                break
            metadata = await self.get_json(str(path.relative_to(self.base_path)))
            created_at = metadata.get("created_at") if metadata else _utc_now_iso()
            ttl_days = metadata.get("ttl_days") if metadata else None
            results.append(StoredObject(key=str(path.relative_to(self.base_path)), created_at=created_at, ttl_days=ttl_days))
        return results

    async def delete(self, key: str) -> None:
        target = self._full_path(key)
        if target.exists():
            await asyncio.to_thread(target.unlink)


class RemoteJSONStorage(Storage):
    def __init__(self, settings: Settings):
        if not settings.blob_base_url:
            raise RuntimeError("Remote storage requires BLOB_BASE_URL")
        self.settings = settings
        self.client = httpx.AsyncClient(
            base_url=settings.blob_base_url.rstrip("/"),
            timeout=settings.request_timeout_seconds,
            headers={"user-agent": "AWS-WEBse/0.1"},
        )

    def _auth_headers(self) -> Dict[str, str]:
        if not self.settings.blob_access_key or not self.settings.blob_secret_key:
            return {}
        token = f"{self.settings.blob_access_key}:{self.settings.blob_secret_key}"
        return {"authorization": f"Basic {token}"}

    async def put_json(self, key: str, data: Dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        response = await self.client.put(f"/{key}", content=payload, headers=self._auth_headers())
        response.raise_for_status()

    async def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        response = await self.client.get(f"/{key}", headers=self._auth_headers())
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def list(self, prefix: str, limit: int = 100) -> List[StoredObject]:
        response = await self.client.get(
            "/_list",
            params={"prefix": prefix, "limit": limit},
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        payload = response.json()
        objects: List[StoredObject] = []
        for item in payload.get("items", []):
            objects.append(
                StoredObject(
                    key=item["key"],
                    created_at=item.get("created_at", _utc_now_iso()),
                    ttl_days=item.get("ttl_days"),
                )
            )
        return objects

    async def delete(self, key: str) -> None:
        response = await self.client.delete(f"/{key}", headers=self._auth_headers())
        response.raise_for_status()

    async def close(self) -> None:
        await self.client.aclose()


def get_storage(settings: Settings) -> Storage:
    if settings.is_production and settings.blob_base_url:
        return RemoteJSONStorage(settings)
    return LocalJSONStorage(settings.local_blob_root)


async def cleanup_expired(storage: Storage, now: Optional[datetime] = None) -> List[str]:
    current = now or datetime.now(timezone.utc)
    removed: List[str] = []
    for namespace in ("news/raw", "news/clustered", "market", "logs"):
        items = await storage.list(namespace, limit=1000)
        for obj in items:
            if obj.ttl_days is None:
                continue
            created_at = datetime.fromisoformat(obj.created_at)
            delta = current - created_at
            if delta.days >= obj.ttl_days:
                await storage.delete(obj.key)
                removed.append(obj.key)
    return removed


__all__ = [
    "Storage",
    "LocalJSONStorage",
    "RemoteJSONStorage",
    "StoredObject",
    "cleanup_expired",
    "get_storage",
]

