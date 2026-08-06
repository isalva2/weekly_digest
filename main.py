import json
import os
import sqlite3
import yaml
from datetime import datetime, timezone

from stages.poll_feeds import poll_feeds
from stages.fetch_abstracts import fetch_abstracts

# Disable age filtering: None means "no max age"
MAX_AGE_DAYS = None


def load_config(config_path: str = "configs/weekly_digest_config.yaml") -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def init_db(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS enriched_articles (
            pii TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            authors TEXT NOT NULL,
            journal TEXT,
            published TEXT,
            article_url TEXT,
            abstract TEXT,
            doi TEXT,
            keywords TEXT NOT NULL,
            open_access INTEGER NOT NULL DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()


def save_enriched_articles(enriched_articles, db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    for article in enriched_articles:
        cur.execute("""
            INSERT OR REPLACE INTO enriched_articles (
                pii,
                title,
                authors,
                journal,
                published,
                article_url,
                abstract,
                doi,
                keywords,
                open_access
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            article.pii,
            article.title,
            json.dumps(article.authors),
            article.journal,
            article.published,
            article.article_url,
            article.abstract,
            article.doi,
            json.dumps(article.keywords),
            1 if article.open_access else 0,
        ))

    conn.commit()
    conn.close()


def load_processed_pii(path: str) -> set[str]:
    if not os.path.exists(path):
        return set()

    with open(path, "r", encoding="utf-8") as file:
        return set(json.load(file))


def save_processed_pii(path: str, processed_pii: set[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(sorted(processed_pii), file, indent=2)


def main():
    config = load_config("configs/weekly_digest_config.yaml")
    feeds = [item["url"] for item in config["feeds"]]

    output_dir = config["paths"]["output_dir"]
    os.makedirs(output_dir, exist_ok=True)

    # Use a single persistent database
    db_path = os.path.join(output_dir, "articles.db")

    processed_pii_path = os.path.join(output_dir, "processed_pii.json")
    processed_pii = load_processed_pii(processed_pii_path)

    now_utc = datetime.now(timezone.utc)
    print(f"Starting full ingest at {now_utc.isoformat()}")

    # Ensure DB exists
    init_db(db_path)

    # IMPORTANT: Use processed_pii and disable age filtering via MAX_AGE_DAYS=None
    raw_articles = poll_feeds(
        feed_urls=feeds,
        mark_seen=False,          # track what we've already seen in logs/seen_pii.json
        max_age_days=MAX_AGE_DAYS,  # None → no date cutoff
        processed_pii=processed_pii, # avoid refetching ones already in DB
    )

    print(f"Articles returned by poll_feeds (new, unprocessed): {len(raw_articles)}")

    if not raw_articles:
        print("No new articles found. Nothing to update.")
        return

    enriched_articles = fetch_abstracts(raw_articles)

    print(f"Articles returned by fetch_abstracts: {len(enriched_articles)}")

    if not enriched_articles:
        print("No articles were successfully enriched. Database not updated.")
        return

    save_enriched_articles(enriched_articles, db_path)

    processed_pii.update(article.pii for article in enriched_articles)
    save_processed_pii(processed_pii_path, processed_pii)

    print(f"Upserted {len(enriched_articles)} articles into {db_path}")


if __name__ == "__main__":
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )

    main()