"""
Stage 2b: Enrich feed articles with abstract + metadata via Elsevier API.

Uses elsapy for the FullDoc PII lookup (abstract + metadata without needing
full-text subscription for many article types). Falls back to a direct
requests call against the Article Retrieval API if elsapy's FullDoc returns
no abstract — some article types (e.g. reviews) require different endpoints.
"""

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Optional
from dotenv import load_dotenv

import requests
from elsapy.elsclient import ElsClient
from elsapy.elsdoc import FullDoc, AbsDoc

from stages.poll_feeds import FeedArticle

logger = logging.getLogger(__name__)

load_dotenv()
API_KEY = os.environ["ELSEVIER_API_KEY"]        # set in .env, never hardcodeTrue
INST_TOKEN = os.environ.get("ELSEVIER_INST_TOKEN", "")  # optional, improves access
RATE_LIMIT_DELAY = 0.5  # seconds between API calls — Elsevier's default quota is 3 req/s


@dataclass
class EnrichedArticle:
    pii: str
    title: str
    authors: list[str]
    journal: str
    published: str
    article_url: str
    abstract: str           # empty string if unavailable
    doi: Optional[str]
    keywords: list[str]
    open_access: bool


def _make_client() -> ElsClient:
    client = ElsClient(API_KEY)
    if INST_TOKEN:
        client.inst_token = INST_TOKEN
    return client


def _fetch_via_elsapy(client: ElsClient, pii: str) -> dict:
    """Try FullDoc first (full text + metadata), fall back to AbsDoc (abstract only)."""
    doc = FullDoc(sd_pii=pii)
    if doc.read(client):
        data = doc.data
        # FullDoc nests content under a coredata key
        core = data.get("full-text-retrieval-response", {}).get("coredata", {})
        return core
    return {}


def _fetch_via_api(pii: str) -> dict:
    """
    Direct call to Elsevier Article Retrieval API.
    Returns abstract + metadata even without full-text subscription.
    Docs: https://dev.elsevier.com/documentation/ArticleRetrievalAPI.wadl
    """
    url = f"https://api.elsevier.com/content/article/pii/{pii}"
    headers = {
        "X-ELS-APIKey": API_KEY,
        "Accept": "application/json",
    }
    if INST_TOKEN:
        headers["X-ELS-Insttoken"] = INST_TOKEN

    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 200:
        return resp.json().get("full-text-retrieval-response", {}).get("coredata", {})
    logger.warning(f"Article API returned {resp.status_code} for PII {pii}")
    return {}


def _extract_fields(core: dict, article: FeedArticle) -> EnrichedArticle:
    """Map Elsevier coredata fields to our EnrichedArticle schema."""

    # Abstract: try several key variants Elsevier uses
    abstract = (
        core.get("dc:description")
        or core.get("prism:teaser")
        or ""
    )

    # DOI
    doi = core.get("prism:doi") or core.get("dc:identifier", "").replace("DOI:", "").strip() or None

    # Keywords: may be a list of dicts or a plain string depending on article type
    raw_kw = core.get("dcterms:subject", [])
    if isinstance(raw_kw, list):
        keywords = [k.get("$", k) if isinstance(k, dict) else str(k) for k in raw_kw]
    elif isinstance(raw_kw, str):
        keywords = [kw.strip() for kw in raw_kw.split(",")]
    else:
        keywords = []

    # Open access flag
    oa = core.get("openaccessFlag", "false")
    open_access = oa is True or str(oa).lower() == "true"

    return EnrichedArticle(
        pii=article.pii,
        title=core.get("dc:title") or article.title,
        authors=article.authors,  # keep parsed RSS authors; API format is more complex
        journal=core.get("prism:publicationName") or article.journal,
        published=core.get("prism:coverDate") or article.published,
        article_url=article.article_url,
        abstract=abstract.strip(),
        doi=doi,
        keywords=keywords,
        open_access=open_access,
    )


def fetch_abstracts(articles: list[FeedArticle]) -> list[EnrichedArticle]:
    """
    For each feed article, retrieve abstract and metadata from Elsevier API.
    Articles with no retrievable abstract are still returned with abstract="",
    so downstream triage can handle them (title-only triage) rather than silently dropping.
    """
    client = _make_client()
    enriched = []

    for i, article in enumerate(articles):
        logger.info(f"Fetching ({i+1}/{len(articles)}): {article.pii}")

        # Try elsapy first, fall back to direct API call
        core = _fetch_via_elsapy(client, article.pii)
        if not core.get("dc:description"):
            logger.debug(f"elsapy returned no abstract for {article.pii}, trying direct API")
            core = _fetch_via_api(article.pii)

        result = _extract_fields(core, article)

        if not result.abstract:
            logger.warning(f"No abstract available for {article.pii} — will triage on title only")

        enriched.append(result)
        time.sleep(RATE_LIMIT_DELAY)  # stay within Elsevier rate limits

    logger.info(f"Enriched {len(enriched)} articles, "
                f"{sum(1 for a in enriched if a.abstract)} with abstracts")
    return enriched


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    from stages.poll_feeds import poll_feeds

    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    feeds = [
        "https://rss.sciencedirect.com/publication/science/09658564",
        "https://rss.sciencedirect.com/publication/science/01912615",
        "https://rss.sciencedirect.com/publication/science/0968090X",
    ]

    raw = poll_feeds(feeds, mark_seen=False)
    print(f"\nPolled {len(raw)} new articles, enriching first 3 as a test...\n")

    sample = fetch_abstracts(raw[:3])
    for a in sample:
        print(f"Title:    {a.title}")
        print(f"Journal:  {a.journal}")
        print(f"DOI:      {a.doi}")
        print(f"OA:       {a.open_access}")
        print(f"Keywords: {', '.join(a.keywords[:5])}")
        # print(f"Abstract: {a.abstract[:200]}..." if a.abstract else "Abstract: [not available]")
        print(f"Abstract: {a.abstract}" if a.abstract else "Abstract: [not available]")
        print()