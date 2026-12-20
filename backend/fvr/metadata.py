from __future__ import annotations

from datetime import date
from bs4 import BeautifulSoup


def extract_metadata(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    def meta(*names):
        for name in names:
            node = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
            if node and node.get("content"):
                return node["content"].strip()
        return None
    raw_date = meta("article:published_time", "date", "pubdate")
    publication_date = None
    if raw_date:
        try:
            publication_date = date.fromisoformat(raw_date[:10])
        except ValueError:
            publication_date = None
    return {
        "page_title": soup.title.get_text(" ", strip=True) if soup.title else None,
        "publisher": meta("author", "og:site_name"),
        "publication_date": publication_date,
        "source_type": "commercial" if meta("og:type") == "product" else "unknown",
        "primary_or_secondary": "unknown",
        "promotional_or_empirical": "promotional" if meta("og:type") == "product" else "unknown",
        "geographic_relevance": "unknown",
    }
