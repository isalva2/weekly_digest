import json
import os
import sqlite3
import yaml

from stages.poll_feeds import poll_feeds
from stages.fetch_abstracts import fetch_abstracts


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


def main():
    # Load the YAML configuration file.
    config = load_config("configs/weekly_digest_config.yaml")

    # Extract just the feed URLs from the feed definitions.
    feeds = [item["url"] for item in config["feeds"]]

    # Read the output directory path from the config.
    output_dir = config["paths"]["output_dir"]

    # Create the directory if it does not already exist.
    os.makedirs(output_dir, exist_ok=True)

    # Build the full path to the SQLite database file.
    db_path = os.path.join(output_dir, "articles.db")

    # Initialize the database schema.
    init_db(db_path)

    # Poll feed items from all configured journals.
    raw_articles = poll_feeds(feeds, mark_seen=False)

    # Enrich each feed article using Elsevier metadata.
    enriched_articles = fetch_abstracts(raw_articles)

    # Save the enriched articles to the configured database file.
    save_enriched_articles(enriched_articles, db_path)

    # Print a summary.
    print(f"Polled {len(raw_articles)} articles")
    print(f"Saved {len(enriched_articles)} articles to {db_path}")


if __name__ == "__main__":
    main()


# def get_all_articles(db_path: str = "articles.db"):
#     # Connect to the database.
#     conn = sqlite3.connect(db_path)
#     cur = conn.cursor()

#     # Select all rows from the enriched_articles table.
#     cur.execute("""
#         SELECT
#             pii,
#             title,
#             authors,
#             journal,
#             published,
#             article_url,
#             abstract,
#             doi,
#             keywords,
#             open_access
#         FROM enriched_articles
#     """)

#     # Fetch all rows and close the connection.
#     rows = cur.fetchall()
#     conn.close()
#     return rows

# def parse_article_row(row):
#     # Convert a raw SQLite row into a Python dictionary with lists restored.
#     return {
#         "pii": row[0],
#         "title": row[1],
#         "authors": json.loads(row[2]),
#         "journal": row[3],
#         "published": row[4],
#         "article_url": row[5],
#         "abstract": row[6],
#         "doi": row[7],
#         "keywords": json.loads(row[8]),
#         "open_access": bool(row[9]),
#     }