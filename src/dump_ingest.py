"""Offline ingestion of Academic Torrents subreddit dumps (Watchful1 format).

The per-subreddit dump collections ship two Zstandard-compressed NDJSON files per
subreddit — `<Subreddit>_submissions.zst` and `<Subreddit>_comments.zst`. This module
streams them without decompressing to disk (the archives use a long zstd window, hence
`max_window_size=2**31`), normalizes both to the pipeline's record shape, and joins
comments onto their submissions via `link_id`.

Downloading the torrents themselves happens out-of-band with a torrent client; point
`iter_subreddit_dump` at the extracted directory.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Iterator

import zstandard


def iter_zst_lines(path: Path) -> Iterator[dict]:
    """Stream JSON objects from a zstd-compressed NDJSON file."""
    with open(path, "rb") as fh:
        dctx = zstandard.ZstdDecompressor(max_window_size=2**31)
        with dctx.stream_reader(fh) as reader:
            text = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
            for line in text:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue  # rare truncated/corrupt lines in the dumps


def normalize_submission(raw: dict) -> dict:
    return {
        "id": raw.get("id"),
        "subreddit": raw.get("subreddit", ""),
        "title": raw.get("title", ""),
        "selftext": raw.get("selftext") or "",
        "url": raw.get("url") or "",
        "author": raw.get("author") or "[deleted]",
        "created_utc": float(raw.get("created_utc") or 0),
        "is_self": bool(raw.get("is_self")),
        "num_comments": raw.get("num_comments", 0),
    }


def normalize_comment(raw: dict) -> dict:
    link_id = raw.get("link_id") or ""
    return {
        "id": raw.get("id"),
        "submission_id": link_id.removeprefix("t3_"),
        "body": raw.get("body") or "",
        "author": raw.get("author") or "[deleted]",
        "created_utc": float(raw.get("created_utc") or 0),
        "distinguished": raw.get("distinguished"),
    }


def dump_paths_for(dump_dir: Path, subreddit: str) -> tuple[Path, Path]:
    return (
        dump_dir / f"{subreddit}_submissions.zst",
        dump_dir / f"{subreddit}_comments.zst",
    )


def iter_subreddit_dump(
    dump_dir: Path,
    subreddit: str,
    start_utc: float | None = None,
    end_utc: float | None = None,
) -> Iterator[dict]:
    """Yield submission records (with joined comments) for one subreddit's dump pair.

    Comments are indexed in one streaming pass, then submissions are streamed and
    joined. The comment index for a single art subreddit fits comfortably in memory;
    for the very largest subreddits, run per-subreddit rather than concatenating.
    """
    submissions_path, comments_path = dump_paths_for(dump_dir, subreddit)
    if not submissions_path.exists():
        raise FileNotFoundError(f"missing dump file: {submissions_path}")

    comments_by_submission: dict[str, list[dict]] = {}
    if comments_path.exists():
        for raw in iter_zst_lines(comments_path):
            comment = normalize_comment(raw)
            if _in_window(comment["created_utc"], start_utc, end_utc):
                comments_by_submission.setdefault(comment["submission_id"], []).append(comment)

    for raw in iter_zst_lines(submissions_path):
        record = normalize_submission(raw)
        if not _in_window(record["created_utc"], start_utc, end_utc):
            continue
        record["comments"] = comments_by_submission.get(record["id"], [])
        yield record


def _in_window(created_utc: float, start_utc: float | None, end_utc: float | None) -> bool:
    if start_utc is not None and created_utc < start_utc:
        return False
    if end_utc is not None and created_utc > end_utc:
        return False
    return True
