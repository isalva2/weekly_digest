import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone, date

# === CONFIG: adjust these paths and window ===
ARTICLES_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/articles.db"

RECENT_PUB_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/recent_articles_pub.db"
RECENT_DOI_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/recent_articles_doi.db"

N_DAYS = 7
# ============================================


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


def guess_date_from_doi(doi: str) -> date | None:
    """
    Heuristically guess a date from a DOI string.
    Very conservative: only returns something if we are reasonably confident.

    Strategy:
    - Find a 4-digit year between 1990 and 2100.
    - Optionally, look for a month right after the year (e.g. 2024.03, 2024-03).
    - If month found, return YYYY-MM-01.
    - Else, return YYYY-01-01.

    Returns a date object or None.
    """
    if not doi:
        return None

    # 4-digit year between 1990 and 2100 (adjust if needed)
    year_matches = re.findall(r"(19[9]\d|20\d{2}|21\d{2})", doi)
    if not year_matches:
        return None

    year = int(year_matches[-1])  # use the last year found as guess

    # Look for a month-like pattern right after the year
    pattern = rf"{year}[\.\-_/](0[1-9]|1[0-2])"
    m = re.search(pattern, doi)
    if m:
        month = int(m.group(1))
        return date(year, month, 1)

    # If we only have a year, use Jan 1 as a rough approximation
    return date(year, 1, 1)


def ensure_db_dir(db_path: str) -> None:
    """
    Ensure the directory for a DB path exists.
    """
    db_dir = os.path.dirname(os.path.abspath(db_path))
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)


def init_recent_db(db_path: str) -> None:
    """
    Initialize a recent_articles.db (either pub-based or doi-based)
    with the same schema as enriched_articles (without any extra columns).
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


def build_recent_by_published(
    articles_db_path: str,
    recent_db_path: str,
    n_days: int,
) -> None:
    """
    Build a recent DB filtered using the 'published' field (YYYY-MM-DD) only,
    with a future-date guard.
    """
    # Remove old DB if present
    if os.path.exists(recent_db_path):
        os.remove(recent_db_path)

    init_recent_db(recent_db_path)

    rows = fetch_all_articles(articles_db_path)

    dst_conn = sqlite3.connect(recent_db_path)
    dst_cur = dst_conn.cursor()

    today = datetime.now(timezone.utc).date()
    cutoff_date = today - timedelta(days=n_days)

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

        # Skip future-dated publications
        if pub_date > today:
            continue

        # Keep only those within last n_days (inclusive)
        if pub_date < cutoff_date:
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

    print(f"[PUBLISHED] Total articles in {articles_db_path}: {total_count}")
    print(f"[PUBLISHED] Articles with published date in last {n_days} days: {kept_count}")
    print(f"[PUBLISHED] Recent DB written to: {recent_db_path}")


def build_recent_by_doi(
    articles_db_path: str,
    recent_db_path: str,
    n_days: int,
) -> None:
    """
    Build a recent DB filtered using a heuristic date guessed from DOI.
    This is experimental and meant for comparison only.
    """
    # Remove old DB if present
    if os.path.exists(recent_db_path):
        os.remove(recent_db_path)

    init_recent_db(recent_db_path)

    rows = fetch_all_articles(articles_db_path)

    dst_conn = sqlite3.connect(recent_db_path)
    dst_cur = dst_conn.cursor()

    today = datetime.now(timezone.utc).date()
    cutoff_date = today - timedelta(days=n_days)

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

        doi_date = guess_date_from_doi(doi)
        if doi_date is None:
            continue

        # Guard against "future" DOI-based dates as well
        if doi_date > today:
            continue

        if doi_date < cutoff_date:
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

    print(f"[DOI] Total articles in {articles_db_path}: {total_count}")
    print(f"[DOI] Articles with DOI-guessed date in last {n_days} days: {kept_count}")
    print(f"[DOI] Recent DB written to: {recent_db_path}")


def main():
    # Build both recent DBs for comparison
    build_recent_by_published(
        articles_db_path=ARTICLES_DB_PATH,
        recent_db_path=RECENT_PUB_DB_PATH,
        n_days=N_DAYS,
    )

    build_recent_by_doi(
        articles_db_path=ARTICLES_DB_PATH,
        recent_db_path=RECENT_DOI_DB_PATH,
        n_days=N_DAYS,
    )


if __name__ == "__main__":
    main()