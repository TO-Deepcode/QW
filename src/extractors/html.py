from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from bs4 import BeautifulSoup

from src.normalization import normalize_text, parse_datetime


@dataclass(slots=True)
class ArticleContent:
    title: Optional[str]
    summary: Optional[str]
    published_at: Optional[str]
    body_text: Optional[str]


class BaseSiteExtractor:
    def extract(self, soup: BeautifulSoup) -> ArticleContent:  # pragma: no cover - interface
        raise NotImplementedError


class GenericExtractor(BaseSiteExtractor):
    def extract(self, soup: BeautifulSoup) -> ArticleContent:
        title = soup.find("meta", property="og:title")
        summary = soup.find("meta", attrs={"name": "description"})
        published = soup.find("meta", property="article:published_time")

        title_text = normalize_text(title["content"] if title and title.has_attr("content") else soup.title.string if soup.title else None)
        summary_text = normalize_text(summary["content"]) if summary and summary.has_attr("content") else None
        published_text = normalize_text(published["content"]) if published and published.has_attr("content") else None

        article = soup.find("article")
        paragraphs = []
        if article:
            for paragraph in article.find_all(["p", "li"]):
                text = normalize_text(paragraph.get_text(separator=" "))
                if text:
                    paragraphs.append(text)
        else:
            for paragraph in soup.find_all("p"):
                text = normalize_text(paragraph.get_text(separator=" "))
                if text:
                    paragraphs.append(text)
        body = "\n".join(paragraphs) if paragraphs else None
        return ArticleContent(title=title_text, summary=summary_text, published_at=published_text, body_text=body)


def extract_article_from_html(html: str) -> ArticleContent:
    soup = BeautifulSoup(html, "html.parser")
    extractor = GenericExtractor()
    return extractor.extract(soup)


__all__ = ["ArticleContent", "BaseSiteExtractor", "GenericExtractor", "extract_article_from_html"]

