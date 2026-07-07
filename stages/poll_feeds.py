"""
Stage 2a: Poll RSS feeds.

Reads all configured journal RSS feeds, parses new items since the last run,
and returns structured article records keyed by PII for deduplication.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import feedparser
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SEEN_IDS_PATH = Path("logs/seen_pii.json")


@dataclass
class FeedArticle:
    pii: str
    title: str
    authors: list[str]
    journal: str
    published: str          # "September 2026" — as-is from feed
    article_url: str
    feed_url: str


def _extract_pii(id_url: str) -> str | None:
    """Pull the PII from a ScienceDirect article id URL."""
    match = re.search(r"/pii/([A-Z0-9]+)", id_url)
    return match.group(1) if match else None


def _parse_authors(summary_html: str) -> list[str]:
    """Extract authors from the summary HTML snippet."""
    soup = BeautifulSoup(summary_html, "html.parser")
    text = soup.get_text()
    # Summary format: "Publication date: ...\nSource: ...\nAuthor(s): A, B, C"
    match = re.search(r"Author\(s\):\s*(.+)", text)
    if not match:
        return []
    return [a.strip() for a in match.group(1).split(",")]


def _parse_journal(summary_html: str) -> str:
    """Extract journal name from summary HTML."""
    soup = BeautifulSoup(summary_html, "html.parser")
    bold = soup.find("b")
    if bold and bold.next_sibling:
        # "Source: Journal Name, Volume N" → "Journal Name"
        source = str(bold.next_sibling).strip().lstrip(":")
        return source.split(",")[0].strip()
    return ""


def _load_seen_pii() -> set[str]:
    if SEEN_IDS_PATH.exists():
        return set(json.loads(SEEN_IDS_PATH.read_text()))
    return set()


def _save_seen_pii(seen: set[str]):
    SEEN_IDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEEN_IDS_PATH.write_text(json.dumps(sorted(seen), indent=2))


def poll_feeds(feed_urls: list[str], mark_seen: bool = True) -> list[FeedArticle]:
    """
    Poll each RSS feed, return only articles not seen in previous runs.
    If mark_seen=True, updates the seen-PII store (set False for dry runs).
    """
    seen_pii = _load_seen_pii()
    new_articles: list[FeedArticle] = []
    newly_seen: set[str] = set()

    for url in feed_urls:
        logger.info(f"Polling: {url}")
        feed = feedparser.parse(url)

        if feed.bozo:
            logger.warning(f"Feed parse warning for {url}: {feed.bozo_exception}")

        for entry in feed.entries:
            pii = _extract_pii(entry.get("id", ""))
            if not pii:
                logger.debug(f"Could not extract PII from entry: {entry.get('id')}")
                continue

            if pii in seen_pii:
                continue  # already processed in a previous run

            summary_html = entry.get("summary", "")
            article = FeedArticle(
                pii=pii,
                title=entry.get("title", "").strip(),
                authors=_parse_authors(summary_html),
                journal=_parse_journal(summary_html),
                published=_parse_published(summary_html),
                article_url=entry.get("id", ""),  # clean URL without tracking params
                feed_url=url,
            )
            new_articles.append(article)
            newly_seen.add(pii)

        logger.info(f"  → {len([a for a in new_articles if a.feed_url == url])} new articles")

    if mark_seen and newly_seen:
        _save_seen_pii(seen_pii | newly_seen)
        logger.info(f"Marked {len(newly_seen)} new PIIs as seen")

    return new_articles


def _parse_published(summary_html: str) -> str:
    soup = BeautifulSoup(summary_html, "html.parser")
    text = soup.get_text()
    match = re.search(r"Publication date:\s*(.+?)(?:\n|$)", text)
    return match.group(1).strip() if match else ""


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    feeds = [
        "https://rss.sciencedirect.com/publication/science/09658564",  # TR Part A
        "https://rss.sciencedirect.com/publication/science/01912615",  # TR Part B
        "https://rss.sciencedirect.com/publication/science/0968090X",  # TR Part C
    ]

    # Dry run — don't mark as seen so you can re-run against the same data
    articles = poll_feeds(feeds, mark_seen=False)
    print(f"\nFound {len(articles)} new articles across {len(feeds)} feeds\n")
    for a in articles[:5]:
        print(f"  [{a.journal[:30]}] {a.title[:60]}")
        print(f"    PII: {a.pii} | Authors: {', '.join(a.authors[:2])}")