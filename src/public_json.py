"""Unauthenticated public `.json` endpoints, for small-scale validation only.

Appending `.json` to a public Reddit URL returns the listing without developer
credentials. This only exposes the recent front-page feed of a subreddit — useless for
bulk history — but it is ideal for validating the keyword-matching and media-filter
logic against a handful of real, current posts before aiming the pipeline at a
multi-gigabyte offline dump.
"""

from __future__ import annotations

import time

import requests

USER_AGENT = "cmu-ai-art-study/0.1 (academic research; validation only)"
REQUEST_INTERVAL_S = 2.0


def fetch_new_posts(subreddit: str, limit: int = 25, with_comments: bool = False) -> list[dict]:
    """Fetch the newest posts from r/<subreddit> via the public .json endpoint."""
    from src.dump_ingest import normalize_comment, normalize_submission

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    url = f"https://www.reddit.com/r/{subreddit}/new.json"
    response = session.get(url, params={"limit": min(limit, 100)}, timeout=30)
    response.raise_for_status()
    children = response.json().get("data", {}).get("children", [])

    records = []
    for child in children:
        record = normalize_submission(child.get("data", {}))
        record["comments"] = []
        if with_comments and record.get("num_comments"):
            time.sleep(REQUEST_INTERVAL_S)
            record["comments"] = _fetch_comments(session, record["id"])
        records.append(record)
    return records


def _fetch_comments(session: requests.Session, submission_id: str) -> list[dict]:
    from src.dump_ingest import normalize_comment

    response = session.get(f"https://www.reddit.com/comments/{submission_id}.json", timeout=30)
    if response.status_code != 200:
        return []
    payload = response.json()
    if len(payload) < 2:
        return []
    comments = []
    stack = payload[1].get("data", {}).get("children", [])
    while stack:
        child = stack.pop()
        if child.get("kind") != "t1":
            continue
        data = child.get("data", {})
        comment = normalize_comment(data)
        comment["submission_id"] = submission_id
        comments.append(comment)
        replies = data.get("replies")
        if isinstance(replies, dict):
            stack.extend(replies.get("data", {}).get("children", []))
    return comments
