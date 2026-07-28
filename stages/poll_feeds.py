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

from datetime import datetime, timedelta, timezone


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

def _entry_datetime(entry):
    """
    Return the RSS publication or update time as a timezone-aware datetime.

    The function prefers the publication timestamp because the weekly
    digest should normally be based on when an article was published.
    If publication time is unavailable, it falls back to the update time.
    """
    # Prefer the publication timestamp supplied by the RSS feed.
    time_struct = entry.get("published_parsed")

    # Fall back to the update timestamp if no publication timestamp exists.
    if time_struct is None:
        time_struct = entry.get("updated_parsed")

    # Return None when the feed provides neither timestamp.
    if time_struct is None:
        return None

    # Convert the feedparser time structure to a UTC datetime.
    return datetime(
        time_struct.tm_year,
        time_struct.tm_mon,
        time_struct.tm_mday,
        time_struct.tm_hour,
        time_struct.tm_min,
        time_struct.tm_sec,
        tzinfo=timezone.utc,
    )

def poll_feeds(feed_urls: list[str], mark_seen: bool = True, max_age_days: int | None = 7, processed_pii: set[str] | None = None,
) -> list[FeedArticle]:
    """
    Poll each RSS feed, return only articles not seen in previous runs.
    If mark_seen=True, updates the seen-PII store (set False for dry runs).
    """
    seen_pii = _load_seen_pii() if mark_seen else set()
    processed_pii = processed_pii or set()
    new_articles: list[FeedArticle] = []
    newly_seen: set[str] = set()

    cutoff = None
    if max_age_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days = max_age_days)

    for url in feed_urls:
        logger.info(f"Polling: {url}")
        feed = feedparser.parse(url)

        if feed.bozo:
            logger.warning(f"Feed parse warning for {url}: {feed.bozo_exception}")

        feed_article_count = 0
        total_entries = 0
        skipped_seen = 0
        skipped_processed = 0
        skipped_old = 0
        skipped_undated = 0

        for entry in feed.entries:
                
            total_entries += 1

            pii = _extract_pii(entry.get("id", ""))
            if not pii:
                logger.debug(f"Could not extract PII from entry: {entry.get('id')}")
                continue

            if pii in seen_pii:
                skipped_seen += 1
                continue  # already processed in a previous run

            if pii in processed_pii:
                skipped_processed += 1
                continue

            if pii in newly_seen:
                continue

            if cutoff is not None:
                entry_datetime = _entry_datetime(entry)

                if entry_datetime is None:
                    skipped_undated += 1
                    logger.warning(
                        f"Skipping undated article {pii}: {entry.get('title', '')}"
                    )
                    continue
                
                if entry_datetime < cutoff:
                    skipped_old += 1
                    continue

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
            feed_article_count += 1

        logger.info(f"  → {len([a for a in new_articles if a.feed_url == url])} new articles")
        logger.info("Total RSS entries: %d", total_entries)
        logger.info("Skipped because already seen: %d", skipped_seen)
        logger.info("Skipped because already processed: %d", skipped_processed)
        logger.info("Skipped because too old: %d", skipped_old)
        logger.info("Skipped because undated: %d", skipped_undated)
        logger.info("Articles returned for enrichment: %d", len(new_articles))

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