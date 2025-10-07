from __future__ import annotations

import hashlib
from typing import Dict, Iterable, Optional, Tuple

from rapidfuzz import fuzz


def compute_content_hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
    return digest.hexdigest()


class DedupeIndex:
    """In-memory helper to avoid emitting duplicate items within a batch."""

    def __init__(self) -> None:
        self._hashes: set[str] = set()
        self._titles: Dict[str, str] = {}

    def add(self, key: str, title: str) -> None:
        self._hashes.add(key)
        self._titles[key] = title

    def seen(self, key: str) -> bool:
        return key in self._hashes

    def is_title_similar(self, title: str, threshold: float) -> Optional[Tuple[str, float]]:
        for existing_key, existing_title in self._titles.items():
            similarity = fuzz.token_set_ratio(title, existing_title) / 100.0
            if similarity >= threshold:
                return existing_key, similarity
        return None


__all__ = ["DedupeIndex", "compute_content_hash"]

