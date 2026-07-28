import json
import os
import sqlite3
import yaml
from datetime import datetime, timedelta, timezone

from stages.poll_feeds import poll_feeds
from stages.fetch_abstracts import fetch_abstracts

MAX_AGE_DAYS = 7

def load_config(config_path: str = "configs/weekly_digest_config.yaml") -> dict:
    # Open the YAML config file and parse it into a Python dictionary.
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def init_db(db_path: str) -> None:
    # Connect to the SQLite database file.
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Create the enriched_articles table if it does not already exist.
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

    # Save schema changes and close the connection.
    conn.commit()
    conn.close()


def save_enriched_articles(enriched_articles, db_path: str) -> None:
    # Connect to the SQLite database file.
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Insert or replace one row per enriched article.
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

    # Commit all inserts and close.
    conn.commit()
    conn.close()


def load_processed_pii(path: str) -> set[str]:
    """
    Load the PIIs of articles that were successfully enriched and saved.

    This file stores identifiers only, not full article records.
    """
    if not os.path.exists(path):
        return set()

    with open(path, "r", encoding="utf-8") as file:
        return set(json.load(file))


def save_processed_pii(path: str, processed_pii: set[str]) -> None:
    """
    Save successfully processed PIIs after the database update completes.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(sorted(processed_pii), file, indent=2)


def main():
    # Load configuration and identify the configured RSS feeds.
    config = load_config("configs/weekly_digest_config.yaml")
    feeds = [item["url"] for item in config["feeds"]]

    # Create the output directory if it does not already exist.
    output_dir = config["paths"]["output_dir"]
    os.makedirs(output_dir, exist_ok=True)

    # Define the permanent recent-article database and a temporary replacement.
    db_path = os.path.join(output_dir, "recent_articles.db")
    temp_db_path = os.path.join(output_dir, "recent_articles.db.tmp")

    # Store only successful-processing identifiers outside the article database.
    processed_pii_path = os.path.join(output_dir, "processed_pii.json")

    # Remove an incomplete temporary database from a previous failed run.
    if os.path.exists(temp_db_path):
        os.remove(temp_db_path)

    # Load identifiers that have already been successfully processed.
    processed_pii = load_processed_pii(processed_pii_path)

    # Calculate the cutoff once for this run.
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)

    try:
        # Poll only RSS entries that are recent and not previously processed.
        raw_articles = poll_feeds(
            feed_urls=feeds,
            mark_seen=False,
            max_age_days=MAX_AGE_DAYS,
            processed_pii=set(),
        )

        print(f"Articles returned by poll_feeds: {len(raw_articles)}")


        # Fetch abstracts only for articles that passed the filters.
        enriched_articles = fetch_abstracts(raw_articles)

        print(f"Articles returned by fetch_abstracts: {len(enriched_articles)}")


        # Create a new temporary database containing this run's results.
        init_db(temp_db_path)

        # Save the successfully enriched articles to the temporary database.
        save_enriched_articles(enriched_articles, temp_db_path)

        # Replace the old seven-day database only after all processing succeeds.
        os.replace(temp_db_path, db_path)

        # Record only PIIs that were successfully saved.
        processed_pii.update(article.pii for article in enriched_articles)
        save_processed_pii(processed_pii_path, processed_pii)

        # Report the result of the successful run.
        print(f"Saved {len(enriched_articles)} recent articles to {db_path}")

    except Exception:
        # Delete the incomplete temporary database.
        if os.path.exists(temp_db_path):
            os.remove(temp_db_path)

        # Preserve the previous recent database and re-raise the failure.
        raise

if __name__ == "__main__":
    import logging

    # Display INFO-level messages from poll_feeds.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    )

    # Execute the main workflow.
    main()