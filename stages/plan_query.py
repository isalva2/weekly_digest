"""
Stage 1: Plan search queries.

Given a domain description, a seed topic list, and last week's digest themes,
ask the local model to propose this week's arXiv search queries.

Agentic, but lightly scaffolded — the model chooses *which* queries to run,
not whether to search at all.
"""

import json
import logging
from dataclasses import dataclass, field

import ollama

logger = logging.getLogger(__name__)

MAX_QUERIES = 6
MODEL = "gemma4:e4b"  # swap for whatever you've benchmarked best on this stage
MAX_RETRIES = 3


@dataclass
class QueryPlan:
    category: str
    keywords: str
    rationale: str


PROMPT_TEMPLATE = """You are planning this week's arXiv search for the following domain.

Domain focus:
{domain_description}

Seed topics to consider (not exhaustive — you may propose adjacent topics if
clearly relevant, but stay within the domain focus):
{seed_topics}

Themes covered in last week's digest (avoid pure repetition unless there's
clear new activity on these exact topics):
{last_week_themes}

Propose {max_queries} or fewer arXiv search queries for this week. Each query
should combine an arXiv category with keywords likely to surface relevant new
papers. Favor specificity over breadth — narrow, well-targeted queries beat
one broad query that returns noise.

Valid arXiv categories include: cs.LG, cs.CL, cs.AI, cs.CV, cs.NE, stat.ML,
math.OC (use only categories relevant to the domain).

Respond with ONLY a JSON array, no other text, in this exact shape:
[
  {{"category": "cs.LG", "keywords": "sparse attention long context", "rationale": "one sentence"}}
]
"""


def build_prompt(domain_description: str, seed_topics: list[str], last_week_themes: list[str]) -> str:
    return PROMPT_TEMPLATE.format(
        domain_description=domain_description,
        seed_topics="\n".join(f"- {t}" for t in seed_topics) or "(none provided)",
        last_week_themes="\n".join(f"- {t}" for t in last_week_themes) or "(no prior digest)",
        max_queries=MAX_QUERIES,
    )


def _parse_and_validate(raw: str) -> list[QueryPlan]:
    data = json.loads(raw)  # raises if not valid JSON

    # Accept either a bare array or an object wrapping the array under
    # any single key (models commonly wrap even when told not to)
    if isinstance(data, dict):
        if len(data) == 1:
            data = next(iter(data.values()))
        elif "queries" in data:
            data = data["queries"]

    if not isinstance(data, list) or len(data) == 0:
        raise ValueError(f"Expected a non-empty JSON array, got: {type(data)}")

    plans = []
    for item in data[:MAX_QUERIES]:
        if not all(k in item for k in ("category", "keywords", "rationale")):
            raise ValueError(f"Missing required field in: {item}")
        plans.append(QueryPlan(
            category=item["category"].strip(),
            keywords=item["keywords"].strip(),
            rationale=item["rationale"].strip(),
        ))
    return plans


def plan_queries(
    domain_description: str,
    seed_topics: list[str],
    last_week_themes: list[str],
) -> list[QueryPlan]:
    """
    Calls the local model to propose search queries. Retries on malformed
    output, falling back to seed topics directly if all retries fail.
    """
    prompt = build_prompt(domain_description, seed_topics, last_week_themes)

    for attempt in range(1, MAX_RETRIES + 1):
        response = ollama.chat(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            format="json",
            options={
                "temperature": 0.3,
                "num_predict": 8192,
                "num_ctx": 8192

            },
        )
        raw = response["message"]["content"]
        if response.get("done_reason") == "length":
            logger.warning(f"Stage 1 attempt {attempt}: response hit num_predict limit before finishing")

        try:
            plans = _parse_and_validate(raw)
            logger.info(f"Stage 1: planned {len(plans)} queries on attempt {attempt}")
            return plans
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning(f"Stage 1 attempt {attempt} failed validation: {e}\nRaw output: {raw[:500]}")

    # Fallback: degrade gracefully rather than crash the whole weekly run
    logger.error("Stage 1: all retries failed, falling back to seed topics as raw queries")
    return [
        QueryPlan(category="cs.LG", keywords=topic, rationale="fallback: seed topic used directly")
        for topic in seed_topics[:MAX_QUERIES]
    ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    domain = "efficient inference and serving for large language models"
    seeds = ["KV cache compression", "speculative decoding", "quantization for LLM inference", "sparse attention"]
    last_week = ["Speculative decoding throughput improvements", "INT4 quantization techniques"]

    plans = plan_queries(domain, seeds, last_week)
    for p in plans:
        print(f"[{p.category}] {p.keywords} — {p.rationale}")