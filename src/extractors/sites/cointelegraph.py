from __future__ import annotations

from bs4 import BeautifulSoup

from src.extractors.html import ArticleContent, BaseSiteExtractor
from src.normalization import normalize_text


class CoinTelegraphExtractor(BaseSiteExtractor):
    """Extracts CoinTelegraph articles which use section tags."""

    def extract(self, soup: BeautifulSoup) -> ArticleContent:
        title_node = soup.find("h1")
        summary_node = soup.find("p", class_="post__lead")
        time_node = soup.find("time")
        article_body = soup.find("div", class_="post-content")

        paragraphs = []
        if article_body:
            for paragraph in article_body.find_all("p"):
                text = normalize_text(paragraph.get_text(separator=" "))
                if text:
                    paragraphs.append(text)
        body = "\n".join(paragraphs) if paragraphs else None

        return ArticleContent(
            title=normalize_text(title_node.get_text() if title_node else None),
            summary=normalize_text(summary_node.get_text() if summary_node else None),
            published_at=time_node["datetime"] if time_node and time_node.has_attr("datetime") else None,
            body_text=body,
        )


__all__ = ["CoinTelegraphExtractor"]

