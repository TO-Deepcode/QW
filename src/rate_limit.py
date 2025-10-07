from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Dict


@dataclass
class Bucket:
    tokens: float
    last_refill: float


class RateLimiter:
    """Simple async token bucket limiter keyed per domain."""

    def __init__(self, rate_per_second: float, capacity: float = 1.0):
        self.rate = rate_per_second
        self.capacity = capacity
        self._buckets: Dict[str, Bucket] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, key: str) -> None:
        async with self._lock:
            bucket = self._buckets.get(key)
            now = time.monotonic()
            if bucket is None:
                bucket = Bucket(tokens=self.capacity, last_refill=now)
                self._buckets[key] = bucket
            elapsed = now - bucket.last_refill
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.rate)
            bucket.last_refill = now
            if bucket.tokens >= 1:
                bucket.tokens -= 1
                return
            wait_time = (1 - bucket.tokens) / self.rate if self.rate else 0
        if wait_time > 0:
            await asyncio.sleep(wait_time)
            await self.acquire(key)


__all__ = ["RateLimiter"]

