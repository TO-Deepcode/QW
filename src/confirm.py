from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Tuple

from rapidfuzz import fuzz

from src.normalization import normalize_title
from src.schemas import NewsCluster, NewsClusterLink, NewsItem

SOURCE_WEIGHTS: Dict[str, int] = {
    "coindesk": 1,
    "theblock": 1,
    "blockworks": 1,
    "cryptopanic": 2,
    "messari": 1,
}

NEGATIVE_KEYWORDS = ("hack", "scam", "lawsuit", "lawsuit", "attack", "breach")
POSITIVE_KEYWORDS = ("approval", "record", "growth", "partnership", "funding")


def extract_entities(text: str) -> List[str]:
    entities: List[str] = []
    for token in text.split():
        clean = token.strip(".,:;!?")
        if clean.upper() in {"BTC", "ETH", "SOL", "USDT", "SEC", "ETF", "BTC-ETF"}:
            entities.append(clean.upper())
        elif clean.isupper() and 2 <= len(clean) <= 5:
            entities.append(clean)
    return list(dict.fromkeys(entities))


def _sentiment_hint(text: str) -> str | None:
    lowered = text.lower()
    if any(word in lowered for word in NEGATIVE_KEYWORDS):
        return "negative"
    if any(word in lowered for word in POSITIVE_KEYWORDS):
        return "positive"
    return None


def cluster_news(items: Iterable[NewsItem], threshold: float, window_minutes: int) -> List[NewsCluster]:
    clusters: List[Dict[str, any]] = []
    window = timedelta(minutes=window_minutes)

    for item in sorted(items, key=lambda i: i.published_at or i.fetched_at):
        title = normalize_title(item.title) or item.title
        matched_cluster = None
        best_similarity = 0.0
        for cluster in clusters:
            similarity = fuzz.token_set_ratio(title, cluster["canonical_title"]) / 100.0
            time_delta = abs((item.published_at or item.fetched_at) - cluster["first_seen"])
            if similarity >= threshold and time_delta <= window:
                if similarity > best_similarity:
                    matched_cluster = cluster
                    best_similarity = similarity
        if matched_cluster is None:
            matched_cluster = {
                "id": str(uuid.uuid4()),
                "canonical_title": title,
                "items": [],
                "first_seen": item.published_at or item.fetched_at,
                "last_seen": item.published_at or item.fetched_at,
                "entities": extract_entities(title),
            }
            clusters.append(matched_cluster)
        matched_cluster["items"].append((item, best_similarity or 1.0))
        matched_cluster["last_seen"] = max(matched_cluster["last_seen"], item.published_at or item.fetched_at)
        matched_cluster["entities"] = list(dict.fromkeys(matched_cluster["entities"] + extract_entities(title)))

    enriched: List[NewsCluster] = []
    now = datetime.now(timezone.utc)
    for cluster in clusters:
        items_with_scores: List[Tuple[NewsItem, float]] = cluster["items"]
        source_bonus = sum(SOURCE_WEIGHTS.get(item.source.lower(), 0) for item, _ in items_with_scores)
        avg_similarity = sum(score for _, score in items_with_scores) / max(len(items_with_scores), 1)
        age_minutes = (now - cluster["first_seen"]).total_seconds() / 60.0
        freshness = max(0.0, 1 - (age_minutes / window_minutes))
        entity_bonus = min(len(cluster["entities"]), 3) * 0.1
        score = round(avg_similarity * 0.6 + source_bonus * 0.3 + freshness * 0.05 + entity_bonus, 4)

        summary = items_with_scores[0][0].summary if items_with_scores[0][0].summary else items_with_scores[0][0].title
        sentiment = _sentiment_hint(cluster["canonical_title"])
        links = [
            NewsClusterLink(source=item.source, url=item.url, title=item.title)
            for item, _ in items_with_scores
        ]
        enriched.append(
            NewsCluster(
                cluster_id=cluster["id"],
                canonical_title=cluster["canonical_title"],
                summary=summary,
                score=score,
                source_count=len(items_with_scores),
                entities=cluster["entities"],
                sentiment_hint=sentiment,
                first_seen=cluster["first_seen"],
                last_seen=cluster["last_seen"],
                links=links,
            )
        )
    return enriched


__all__ = ["cluster_news"]

