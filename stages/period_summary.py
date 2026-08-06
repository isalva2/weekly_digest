import os
import sqlite3
from datetime import date, timedelta, datetime
from typing import List, Tuple, Optional

from langchain_ollama import ChatOllama

###############################################
# Configuration
###############################################

ARTICLES_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/articles.db"
TABLE_NAME = "enriched_articles"

PERIOD_SUMMARY_DB_PATH = "/gpfs/fs1/home/masonj/move-fm/weekly_digest/data/period_summaries.db"

llm = ChatOllama(
    model="gemma3:27b",
    temperature=0,
    num_predict=4096,  # increased output length
    # No format="json"; we want plain text
)

###############################################
# Prompts (plain text outputs)
###############################################

# Prompt for summarizing a single batch of abstracts
BATCH_SUMMARY_PROMPT = """
You are an expert scientific analyst.

You will be given a small collection of research articles (titles, journals, abstracts)
from a single time period.

Write a concise summary (1–2 paragraphs) that synthesizes:
- Main themes and topics.
- Methods and data types commonly used.
- Any particularly notable findings or ideas.

Important constraints:
- Do NOT list every article one by one.
- Do NOT return JSON.
- Do NOT use bullet points or headings.
- Return ONLY 1–2 paragraphs of prose.
"""

# Prompt for summarizing the whole period from batch summaries
PERIOD_SUMMARY_FROM_BATCHES_PROMPT = """
You are an expert scientific analyst.

You will be given several short summaries, each describing a subset of research articles
from the same time period.

Your task is to:
1. Write a detailed, structured summary of the *overall* research in that period
   in natural language prose (3–5 paragraphs).
2. Identify the three most notable articles in the period (based on significance,
   novelty, or potential impact) and list their titles at the end.

Important constraints:
- Do NOT list every article one by one in the summary.
- Do NOT return JSON.
- Do NOT use bullet points or headings in the summary text.
- Do NOT ask follow-up questions.
- You are writing a static report, not an interactive conversation.

Write 3–5 well-organized paragraphs of prose that synthesize:
  * Main themes and topics.
  * Methods and data types commonly used.
  * Key findings and notable results.
  * Emerging trends, gaps, or open questions.

At the very end, after the paragraphs, add a section in exactly the following format:

Top 3 notable articles:
1. <Title 1>
2. <Title 2>
3. <Title 3>
"""

CHANGE_PROMPT = """
You are an expert scientific analyst.

You will be given two summaries:
- A previous period summary.
- A current period summary.

Your task is to describe, in 1–3 concise paragraphs of natural language prose,
what has changed between the two periods.

Important constraints:
- Do NOT use bullet points or headings.
- Do NOT ask follow-up questions.
- Do NOT return JSON.
- Return ONLY prose paragraphs describing the changes.

Focus on:
- New themes or topics that appeared.
- Themes or topics that decreased or disappeared.
- Changes in methods or data types.
- Changes in emphasis (e.g., more policy-oriented vs more methodological).
- Notable shifts in disciplines, journals, or application areas.
"""

###############################################
# DB Helpers
###############################################

def ensure_period_summary_db(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS period_summaries (
            period_key         TEXT PRIMARY KEY,
            period_label       TEXT,
            start_date         TEXT,
            end_date           TEXT,
            created_at         TEXT,
            summary_text       TEXT,
            top_notable_titles TEXT,
            changes_vs_previous TEXT
        )
    """)

    conn.commit()
    return conn


def period_key_from_dates(start_date: date, end_date: date) -> str:
    return f"{start_date.isoformat()}_to_{end_date.isoformat()}"


def save_period_summary_to_db(
    start_date: date,
    end_date: date,
    summary_text: str,
    top_notable_titles: str,
    changes_vs_previous: str = "",
) -> None:
    conn = ensure_period_summary_db(PERIOD_SUMMARY_DB_PATH)
    cur = conn.cursor()

    period_key = period_key_from_dates(start_date, end_date)
    period_label = f"{start_date.isoformat()} to {end_date.isoformat()}"
    created_at = datetime.utcnow().isoformat()

    cur.execute("""
        INSERT OR REPLACE INTO period_summaries (
            period_key,
            period_label,
            start_date,
            end_date,
            created_at,
            summary_text,
            top_notable_titles,
            changes_vs_previous
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        period_key,
        period_label,
        start_date.isoformat(),
        end_date.isoformat(),
        created_at,
        summary_text,
        top_notable_titles,
        changes_vs_previous,
    ))

    conn.commit()
    conn.close()

###############################################
# Article Fetching
###############################################

def fetch_articles_for_period(
    articles_db_path: str,
    start_date: date,
    end_date: date,
) -> List[Tuple]:
    if not os.path.exists(articles_db_path):
        raise FileNotFoundError(f"Source articles DB not found: {articles_db_path}")

    conn = sqlite3.connect(articles_db_path)
    cur = conn.cursor()

    start_str = start_date.isoformat()
    end_str = end_date.isoformat()

    cur.execute(f"""
        SELECT
            pii,
            title,
            journal,
            published,
            abstract
        FROM {TABLE_NAME}
        WHERE published >= ?
          AND published <= ?
        ORDER BY published, journal, title
    """, (start_str, end_str))

    rows = cur.fetchall()
    conn.close()
    return rows


def build_period_corpus(rows: List[Tuple]) -> List[str]:
    """
    Build a list of textual blocks, one per article.
    Each row: (pii, title, journal, published, abstract)
    """
    blocks = []
    for pii, title, journal, published, abstract in rows:
        if not abstract:
            continue
        block = (
            f"PII: {pii}\n"
            f"Title: {title}\n"
            f"Journal: {journal}\n"
            f"Published: {published}\n"
            f"Abstract:\n{abstract}\n"
            "------------------------------------------------------------"
        )
        blocks.append(block)
    return blocks

###############################################
# Helper: summarize one batch of article blocks
###############################################

def summarize_batch(blocks: List[str]) -> str:
    """
    Summarize a small batch of article text blocks (1–2 paragraphs).
    """
    corpus = "\n\n".join(blocks)

    full_prompt = f"""
{BATCH_SUMMARY_PROMPT}

======================================================
Batch of articles
======================================================

{corpus}
"""

    response = llm.invoke(full_prompt)
    return response.content.strip()

###############################################
# Helper: normalize final summary and extract top titles
###############################################

def normalize_final_summary(raw_text: str) -> tuple[str, str]:
    """
    Split the final period summary into:
      - summary_text: paragraphs
      - top_notable_titles: semicolon-separated titles
    """
    text = raw_text.strip()

    marker = "Top 3 notable articles:"
    summary_part = text
    top_titles_block = ""

    if marker in text:
        parts = text.split(marker, 1)
        summary_part = parts[0].strip()
        top_block = parts[1].strip()

        lines = top_block.splitlines()
        titles = []
        for line in lines:
            line = line.strip()
            if line.startswith("1.") or line.startswith("2.") or line.startswith("3."):
                title = line.split(".", 1)[1].strip() if "." in line else line
                titles.append(title)
        top_titles_block = "; ".join(titles)

    return summary_part, top_titles_block

###############################################
# Period summarization via chunking
###############################################

def summarize_period_plain_chunked(
    start_date: date,
    end_date: date,
    extra_context: Optional[str] = None,
    batch_size: int = 10,
) -> tuple[str, str]:
    """
    Summarize the period [start_date, end_date] by:
      - splitting articles into batches,
      - summarizing each batch,
      - summarizing across batch summaries.

    Returns:
      summary_text: final 3–5 paragraph summary
      top_notable_titles: semicolon-separated titles of top 3 articles
    """
    rows = fetch_articles_for_period(ARTICLES_DB_PATH, start_date, end_date)

    period_label = f"{start_date.isoformat()} to {end_date.isoformat()}"
    if not rows:
        return (f"No articles found for {period_label}.", "")

    # Build per-article blocks and chunk them
    blocks = build_period_corpus(rows)

    batch_summaries = []
    for i in range(0, len(blocks), batch_size):
        batch = blocks[i:i + batch_size]
        if not batch:
            continue
        batch_summary = summarize_batch(batch)
        batch_summaries.append(batch_summary)

    # Now summarize across all batch summaries
    summaries_text = "\n\n======================================================\n\n".join(batch_summaries)

    context_block = ""
    if extra_context:
        context_block = f"""
Additional context:
{extra_context}
"""

    full_prompt = f"""
{PERIOD_SUMMARY_FROM_BATCHES_PROMPT}

======================================================
Period
======================================================

{period_label}

{context_block}

======================================================
Batch summaries
======================================================

{summaries_text}
"""

    response = llm.invoke(full_prompt)
    raw_final = response.content.strip()

    summary_text, top_titles_text = normalize_final_summary(raw_final)
    return summary_text, top_titles_text

###############################################
# Change Analysis (plain text)
###############################################

def analyze_changes_plain(
    previous_summary_text: str,
    current_summary_text: str,
) -> str:
    if not previous_summary_text.strip() or not current_summary_text.strip():
        return ""

    full_prompt = f"""
{CHANGE_PROMPT}

======================================================
Previous Period Summary
======================================================

{previous_summary_text}

======================================================
Current Period Summary
======================================================

{current_summary_text}
"""

    response = llm.invoke(full_prompt)
    return response.content.strip()

###############################################
# Convenience helpers (month, last_n_days)
###############################################

def month_range(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def last_n_days_range(n: int) -> tuple[date, date]:
    end = date.today()
    start = end - timedelta(days=n - 1)
    return start, end

###############################################
# Main
###############################################

def main():
    # Example 1: Summarize August 2026 via chunked summarization
    start_aug, end_aug = month_range(2026, 8)
    summary_aug, titles_aug = summarize_period_plain_chunked(start_aug, end_aug)
    save_period_summary_to_db(start_aug, end_aug, summary_aug, titles_aug)

    print("August 2026 summary stored in DB (chunked):")
    print(f"  DB: {PERIOD_SUMMARY_DB_PATH}")

    # Example 2: Summarize September 2026 via chunking and compute changes vs August
    start_sep, end_sep = month_range(2026, 9)
    summary_sep, titles_sep = summarize_period_plain_chunked(start_sep, end_sep)

    changes_aug_sep = analyze_changes_plain(summary_aug, summary_sep)
    save_period_summary_to_db(start_sep, end_sep, summary_sep, titles_sep, changes_aug_sep)

    print("September 2026 summary + changes vs August stored in DB (chunked):")
    print(f"  DB: {PERIOD_SUMMARY_DB_PATH}")


if __name__ == "__main__":
    main()