import os
import sqlite3
from datetime import datetime, date

# === CONFIG: adjust these ===
ARTICLES_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/articles.db"
MONTH_DB_PATH    = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/month_articles_pub.db"

# Target month/year to filter
TARGET_YEAR  = 2026   # change as needed
TARGET_MONTH = 8      # 1–12, e.g., 8 for August
# ============================


def parse_published_date_iso(published_str: str) -> date | None:
    """
    Parse 'published' in strict ISO format YYYY-MM-DD.
    Returns None if parsing fails.
    """
    if not published_str:
        return None
    try:
        return datetime.strptime(published_str, "%Y-%m-%d").date()
    except ValueError:
        return None


def ensure_db_dir(db_path: str) -> None:
    """
    Ensure the directory for a DB path exists.
    """
    db_dir = os.path.dirname(os.path.abspath(db_path))
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)


def init_month_db(db_path: str) -> None:
    """
    Initialize the month_articles_pub.db with the same schema
    as enriched_articles.
    """
    ensure_db_dir(db_path)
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


def fetch_all_articles(articles_db_path: str):
    """
    Load all rows from enriched_articles in the source DB.
    """
    if not os.path.exists(articles_db_path):
        raise FileNotFoundError(f"Source articles DB not found: {articles_db_path}")

    conn = sqlite3.connect(articles_db_path)
    cur = conn.cursor()

    cur.execute("""
        SELECT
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
        FROM enriched_articles
    """)

    rows = cur.fetchall()
    conn.close()
    return rows


def build_month_articles_db(
    articles_db_path: str,
    month_db_path: str,
    target_year: int,
    target_month: int,
) -> None:
    """
    Create a DB containing all articles whose 'published' date
    falls within the given year and month.

    Future-dated records within that month are included.
    """
    # Remove old month DB if present
    if os.path.exists(month_db_path):
        os.remove(month_db_path)

    # Initialize fresh month DB
    init_month_db(month_db_path)

    rows = fetch_all_articles(articles_db_path)

    dst_conn = sqlite3.connect(month_db_path)
    dst_cur = dst_conn.cursor()

    kept_count = 0
    total_count = len(rows)

    for row in rows:
        (
            pii,
            title,
            authors,
            journal,
            published,
            article_url,
            abstract,
            doi,
            keywords,
            open_access,
        ) = row

        pub_date = parse_published_date_iso(published)
        if pub_date is None:
            continue

        # Include all articles in the target year/month,
        # including those with published dates in the future.
        if pub_date.year != target_year or pub_date.month != target_month:
            continue

        dst_cur.execute("""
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
            pii,
            title,
            authors,
            journal,
            published,
            article_url,
            abstract,
            doi,
            keywords,
            open_access,
        ))
        kept_count += 1

    dst_conn.commit()
    dst_conn.close()

    print(f"Total articles in {articles_db_path}: {total_count}")
    print(f"Articles published in {target_year}-{target_month:02d} (including future dates): {kept_count}")
    print(f"Month DB written to: {month_db_path}")


def main():
    build_month_articles_db(
        articles_db_path=ARTICLES_DB_PATH,
        month_db_path=MONTH_DB_PATH,
        target_year=TARGET_YEAR,
        target_month=TARGET_MONTH,
    )


if __name__ == "__main__":
    main()