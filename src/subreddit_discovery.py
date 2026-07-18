"""Stage 1: build the candidate subreddit list.

Combines the manually curated seed list in config/subreddits.yaml with live PRAW keyword
search, and provides a sampler to pull recent posts from a candidate subreddit so an
ambiguous description can be manually disambiguated.
"""

from __future__ import annotations

import csv
from pathlib import Path

import yaml

from src.reddit_client import get_reddit_client

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "subreddits.yaml"


def load_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def search_candidates(keywords: list[str], limit_per_keyword: int = 25) -> list[dict]:
    """Search Reddit for subreddits matching each keyword. Returns raw candidates for
    manual review; does not apply inclusion/exclusion filtering itself."""
    reddit = get_reddit_client()
    seen: dict[str, dict] = {}
    for keyword in keywords:
        for subreddit in reddit.subreddits.search(keyword, limit=limit_per_keyword):
            name = subreddit.display_name
            if name in seen:
                continue
            seen[name] = {
                "name": name,
                "subscribers": subreddit.subscribers,
                "description": (subreddit.public_description or "").replace("\n", " ")[:300],
                "matched_keyword": keyword,
                "over_18": subreddit.over18,
            }
    return sorted(seen.values(), key=lambda r: r["subscribers"], reverse=True)


def sample_recent_posts(subreddit_name: str, n: int = 5) -> list[dict]:
    """Pull a small sample of recent posts for manual review of an ambiguous subreddit."""
    reddit = get_reddit_client()
    posts = []
    for submission in reddit.subreddit(subreddit_name).new(limit=n):
        posts.append(
            {
                "id": submission.id,
                "title": submission.title,
                "url": submission.url,
                "is_media": bool(submission.url) and not submission.is_self,
            }
        )
    return posts


def write_candidates_csv(candidates: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["name", "subscribers", "description", "matched_keyword", "over_18"]
        )
        writer.writeheader()
        writer.writerows(candidates)
