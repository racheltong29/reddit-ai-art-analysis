"""Stage 2: collect submissions (and comments) and filter to media-attached posts.

Two ingestion paths:
  * `collect_live` — pulls recent submissions directly via PRAW. The Reddit API only
    exposes a limited recent window per listing, so this is meant for contemporary
    collection, not full historical backfill.
  * `load_historical_dump` — reads a local JSONL export (e.g. derived from an Academic
    Torrents / Pushshift historical dump) that has already been downloaded out-of-band;
    this repo does not fetch those dumps itself.

Both paths converge on the same record shape and both run through `filter_media_posts`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Iterator

from src.reddit_client import get_reddit_client

IMAGE_VIDEO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".gifv", ".webp", ".mp4", ".webm")
MEDIA_HOST_MARKERS = ("i.redd.it", "v.redd.it", "i.imgur.com", "gallery")


def submission_to_record(submission) -> dict:
    return {
        "id": submission.id,
        "subreddit": str(submission.subreddit),
        "title": submission.title,
        "selftext": submission.selftext or "",
        "url": submission.url,
        "author": str(submission.author) if submission.author else "[deleted]",
        "created_utc": submission.created_utc,
        "is_self": submission.is_self,
        "num_comments": submission.num_comments,
    }


def comment_to_record(comment, submission_id: str) -> dict:
    return {
        "id": comment.id,
        "submission_id": submission_id,
        "body": comment.body,
        "author": str(comment.author) if comment.author else "[deleted]",
        "created_utc": comment.created_utc,
        "distinguished": comment.distinguished,
    }


def collect_live(subreddit_name: str, limit: int = 1000) -> Iterator[dict]:
    reddit = get_reddit_client()
    for submission in reddit.subreddit(subreddit_name).new(limit=limit):
        record = submission_to_record(submission)
        submission.comments.replace_more(limit=0)
        record["comments"] = [comment_to_record(c, submission.id) for c in submission.comments.list()]
        yield record


def load_historical_dump(path: Path) -> Iterator[dict]:
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def has_attached_media(record: dict) -> bool:
    if record.get("is_self"):
        return False
    url = (record.get("url") or "").lower()
    if any(marker in url for marker in MEDIA_HOST_MARKERS):
        return True
    return url.endswith(IMAGE_VIDEO_EXTENSIONS)


def filter_media_posts(records: Iterable[dict]) -> Iterator[dict]:
    for record in records:
        if has_attached_media(record):
            yield record


def write_jsonl(records: Iterable[dict], output_path: Path) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(output_path, "w") as f:
        for record in records:
            f.write(json.dumps(record) + "\n")
            count += 1
    return count
