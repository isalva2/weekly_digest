"""
rss_inspector.py

Inspect the contents of a ScienceDirect journal RSS feed.
Usage: python rss_inspector.py <rss_url>

Example ScienceDirect RSS URL format:
https://rss.sciencedirect.com/publication/science/ISSN
e.g. https://rss.sciencedirect.com/publication/science/00104655
"""

import sys
import feedparser
import json
from datetime import datetime


def inspect_feed(url: str):
    print(f"\nFetching: {url}\n{'='*60}")
    feed = feedparser.parse(url)

    # Feed-level metadata
    print("\n--- Feed metadata ---")
    print(f"  Title:       {feed.feed.get('title', 'N/A')}")
    print(f"  Subtitle:    {feed.feed.get('subtitle', 'N/A')}")
    print(f"  Link:        {feed.feed.get('link', 'N/A')}")
    print(f"  Updated:     {feed.feed.get('updated', 'N/A')}")
    print(f"  Total items: {len(feed.entries)}")

    if not feed.entries:
        print("\nNo entries found — check the URL is a valid ScienceDirect RSS feed.")
        return

    # Show first 3 entries in full, so you can see every field available
    for i, entry in enumerate(feed.entries[:3]):
        print(f"\n--- Entry {i+1} of {min(3, len(feed.entries))} ---")

        # Print every field the parser found, raw
        for key, value in entry.items():
            # Skip internal feedparser keys
            if key.startswith("_"):
                continue
            # Truncate long values for readability
            if isinstance(value, str) and len(value) > 300:
                value = value[:300] + "... [truncated]"
            print(f"  {key}: {value}")

    # Summary of which fields are consistently present across ALL entries
    print(f"\n--- Field availability across all {len(feed.entries)} entries ---")
    all_keys: dict[str, int] = {}
    for entry in feed.entries:
        for key in entry.keys():
            if not key.startswith("_"):
                all_keys[key] = all_keys.get(key, 0) + 1

    for key, count in sorted(all_keys.items(), key=lambda x: -x[1]):
        pct = int(count / len(feed.entries) * 100)
        bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
        print(f"  {bar} {pct:3d}%  {key}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python rss_inspector.py <rss_url>")
        print("\nTip: ScienceDirect RSS feeds follow this pattern:")
        print("  https://rss.sciencedirect.com/publication/science/<ISSN>")
        print("\nFind the ISSN on the journal's ScienceDirect page (e.g. under 'About the journal').")
        sys.exit(1)

    inspect_feed(sys.argv[1])
