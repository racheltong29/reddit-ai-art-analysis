"""Stage 4: strip automated noise.

* Comments whose body text repeats identically more than DUPLICATE_THRESHOLD times across
  the collected data are dropped (auto-moderator boilerplate, copy-paste spam).
* Comments from authors with "bot" in their username are dropped, unless the comment is
  distinguished as a moderator comment (kept, since a mod flagging a post for review is
  signal, not noise).
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Iterator

DUPLICATE_THRESHOLD = 5


def _is_bot_username(author: str) -> bool:
    return "bot" in (author or "").lower()


def _clean_comments(comments: list[dict], duplicate_bodies: set[str]) -> list[dict]:
    kept = []
    for comment in comments:
        if comment.get("body", "") in duplicate_bodies:
            continue
        if _is_bot_username(comment.get("author", "")) and comment.get("distinguished") != "moderator":
            continue
        kept.append(comment)
    return kept


def find_duplicate_comment_bodies(records: Iterable[dict], threshold: int = DUPLICATE_THRESHOLD) -> set[str]:
    counts: Counter[str] = Counter()
    for record in records:
        for comment in record.get("comments", []):
            body = comment.get("body", "")
            if body:
                counts[body] += 1
    return {body for body, count in counts.items() if count > threshold}


def clean_records(records: list[dict]) -> list[dict]:
    """Two-pass clean: first count duplicate comment bodies across the full record set,
    then drop them (and bot-authored comments) from each record. Records themselves are
    never dropped by this stage, only their comment lists are pruned."""
    duplicate_bodies = find_duplicate_comment_bodies(records)
    cleaned = []
    for record in records:
        new_record = dict(record)
        new_record["comments"] = _clean_comments(record.get("comments", []), duplicate_bodies)
        cleaned.append(new_record)
    return cleaned


def clean_records_iter(records: Iterable[dict]) -> Iterator[dict]:
    yield from clean_records(list(records))
