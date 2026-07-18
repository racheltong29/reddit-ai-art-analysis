"""No-auth archive API clients: Arctic Shift and PullPush.

Volunteer-run Pushshift-ecosystem replacements. No Reddit developer credentials are
needed, but both are heavily rate-limited community services — the built-in limiter
defaults to ~1000 requests/hour and should not be loosened. Use these for supplemental
pulls and edge cases; bulk history belongs to the Academic Torrents dumps
(src/dump_ingest.py).
"""

from __future__ import annotations

import time
from typing import Iterator

import requests

USER_AGENT = "cmu-ai-art-study/0.1 (academic research; contact via repo)"

ARCTIC_SHIFT_BASE = "https://arctic-shift.photon-reddit.com/api"
PULLPUSH_BASE = "https://api.pullpush.io/reddit/search"

# ~1000 requests/hour.
DEFAULT_MIN_INTERVAL_S = 3.6


class RateLimiter:
    def __init__(self, min_interval_s: float = DEFAULT_MIN_INTERVAL_S):
        self.min_interval_s = min_interval_s
        self._last_request = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        self._last_request = time.monotonic()


class ArchiveClient:
    """Shared request plumbing; subclasses map endpoints and normalize records."""

    def __init__(self, rate_limiter: RateLimiter | None = None, max_retries: int = 3):
        self.rate_limiter = rate_limiter or RateLimiter()
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def _get(self, url: str, params: dict) -> dict | list:
        for attempt in range(self.max_retries):
            self.rate_limiter.wait()
            response = self.session.get(url, params=params, timeout=30)
            if response.status_code == 429 or response.status_code >= 500:
                # periodic downtime / throttling is expected on volunteer infra
                time.sleep(2 ** (attempt + 2))
                continue
            response.raise_for_status()
            return response.json()
        response.raise_for_status()
        return {}


class ArcticShiftClient(ArchiveClient):
    def fetch_submissions(self, subreddit: str, after_utc: int | None = None,
                          before_utc: int | None = None, limit: int = 100) -> Iterator[dict]:
        params: dict = {"subreddit": subreddit, "limit": min(limit, 100), "sort": "asc"}
        if after_utc:
            params["after"] = after_utc
        if before_utc:
            params["before"] = before_utc
        while True:
            data = self._get(f"{ARCTIC_SHIFT_BASE}/posts/search", params).get("data", [])
            if not data:
                return
            for raw in data:
                yield raw
            params["after"] = int(data[-1]["created_utc"]) + 1

    def fetch_comments(self, submission_id: str) -> list[dict]:
        data = self._get(
            f"{ARCTIC_SHIFT_BASE}/comments/search",
            {"link_id": f"t3_{submission_id}", "limit": 100},
        )
        return data.get("data", [])


class PullPushClient(ArchiveClient):
    def fetch_submissions(self, subreddit: str, after_utc: int | None = None,
                          before_utc: int | None = None, limit: int = 100) -> Iterator[dict]:
        params: dict = {"subreddit": subreddit, "size": min(limit, 100), "sort": "asc"}
        if after_utc:
            params["after"] = after_utc
        if before_utc:
            params["before"] = before_utc
        while True:
            data = self._get(f"{PULLPUSH_BASE}/submission/", params).get("data", [])
            if not data:
                return
            for raw in data:
                yield raw
            params["after"] = int(data[-1]["created_utc"]) + 1

    def fetch_comments(self, submission_id: str) -> list[dict]:
        data = self._get(f"{PULLPUSH_BASE}/comment/", {"link_id": submission_id, "size": 100})
        return data.get("data", [])


def collect_from_archive(client: ArchiveClient, subreddit: str,
                         after_utc: int | None = None, before_utc: int | None = None,
                         max_submissions: int | None = None) -> Iterator[dict]:
    """Yield pipeline-shaped records (submission + joined comments) from an archive API."""
    from src.dump_ingest import normalize_comment, normalize_submission

    count = 0
    for raw in client.fetch_submissions(subreddit, after_utc, before_utc):
        record = normalize_submission(raw)
        raw_comments = client.fetch_comments(record["id"]) if record.get("num_comments") else []
        record["comments"] = [normalize_comment(c) for c in raw_comments]
        yield record
        count += 1
        if max_submissions is not None and count >= max_submissions:
            return
