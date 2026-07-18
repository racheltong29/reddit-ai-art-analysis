#!/usr/bin/env python
"""Pipeline CLI for the CMU AI-art-detection study.

Stages `discover`, `collect`, `filter`, and `clean` prepare the dataset. The `analyze`
stage — LLM categorization of accusing comments plus the frequency/word-graph/correlation
visuals — is deliberately gated: it refuses to run without `--i-approve-analysis`, so the
cleaned dataset can be reviewed and signed off before any analysis is performed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import cleaning, data_collection, subreddit_discovery
from src.keyword_filter import KeywordFilter


def cmd_discover(args) -> None:
    config = subreddit_discovery.load_config()
    candidates = subreddit_discovery.search_candidates(config["discovery_keywords"])
    subreddit_discovery.write_candidates_csv(candidates, Path(args.output))
    print(f"Wrote {len(candidates)} candidate subreddits to {args.output} for manual review.")


def _included_subreddits(config_path: str) -> list[str]:
    config = subreddit_discovery.load_config(Path(config_path))
    return [entry["name"] for entry in config["include"]]


def _date_to_utc(date_str: str | None) -> float | None:
    if not date_str:
        return None
    from datetime import datetime, timezone

    return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()


def cmd_collect(args) -> None:
    output = Path(args.output)
    start_utc = _date_to_utc(args.start)
    end_utc = _date_to_utc(args.end)

    if args.source == "jsonl":
        records = data_collection.load_historical_dump(Path(args.dump))
    elif args.source == "zst":
        from src import dump_ingest

        if not args.dump_dir:
            sys.exit("--source zst requires --dump-dir pointing at the extracted torrent dumps")

        def _iter_zst():
            for name in _included_subreddits(args.subreddits):
                submissions_path, _ = dump_ingest.dump_paths_for(Path(args.dump_dir), name)
                if not submissions_path.exists():
                    print(f"WARNING: no dump for r/{name} ({submissions_path.name} missing), skipping")
                    continue
                print(f"Parsing dump for r/{name} ...")
                yield from dump_ingest.iter_subreddit_dump(
                    Path(args.dump_dir), name, start_utc=start_utc, end_utc=end_utc
                )

        records = _iter_zst()
    elif args.source in ("arctic", "pullpush"):
        from src import archive_api

        client = (archive_api.ArcticShiftClient() if args.source == "arctic"
                  else archive_api.PullPushClient())

        def _iter_archive():
            for name in _included_subreddits(args.subreddits):
                print(f"Fetching r/{name} from {args.source} (rate-limited) ...")
                yield from archive_api.collect_from_archive(
                    client, name,
                    after_utc=int(start_utc) if start_utc else None,
                    before_utc=int(end_utc) if end_utc else None,
                    max_submissions=args.limit,
                )

        records = _iter_archive()
    elif args.source == "praw":
        def _iter_praw():
            for name in _included_subreddits(args.subreddits):
                print(f"Collecting r/{name} via PRAW ...")
                yield from data_collection.collect_live(name, limit=args.limit)

        records = _iter_praw()
    else:
        sys.exit(f"unknown source: {args.source}")

    count = data_collection.write_jsonl(data_collection.filter_media_posts(records), output)
    print(f"Wrote {count} media-attached submissions to {output}.")


def cmd_validate(args) -> None:
    """Pull a few recent posts via the public .json endpoint and run them through the
    media + keyword filters, to sanity-check the matching logic against live data."""
    from src.public_json import fetch_new_posts

    keyword_filter = KeywordFilter()
    records = fetch_new_posts(args.subreddit, limit=args.limit, with_comments=args.comments)
    media = [r for r in records if data_collection.has_attached_media(r)]
    print(f"r/{args.subreddit}: fetched {len(records)} recent posts, {len(media)} with media")
    for record in media:
        tagged = keyword_filter.tag_record(record)
        status = tagged["ai_relevance"] if tagged else "no match"
        print(f"  [{status:>12}] {record['title'][:70]}")


def cmd_filter(args) -> None:
    keyword_filter = KeywordFilter()
    records = data_collection.load_historical_dump(Path(args.input))
    tagged = list(keyword_filter.filter_records(records))
    data_collection.write_jsonl(tagged, Path(args.output))
    suspected = sum(1 for r in tagged if r["ai_relevance"] == "suspected_ai")
    print(f"Kept {len(tagged)} AI-relevant posts ({suspected} suspected-AI) -> {args.output}")


def cmd_clean(args) -> None:
    records = list(data_collection.load_historical_dump(Path(args.input)))
    cleaned = cleaning.clean_records(records)
    data_collection.write_jsonl(cleaned, Path(args.output))
    before = sum(len(r.get("comments", [])) for r in records)
    after = sum(len(r.get("comments", [])) for r in cleaned)
    print(f"Cleaned {len(cleaned)} posts; comments {before} -> {after} -> {args.output}")


def cmd_analyze(args) -> None:
    if not args.i_approve_analysis:
        sys.exit(
            "The analyze stage runs LLM categorization and produces analysis visuals over the "
            "collected data. Review the cleaned dataset first, then re-run with "
            "--i-approve-analysis to confirm sign-off."
        )
    from src import analysis_viz, heuristic_extraction

    records = list(data_collection.load_historical_dump(Path(args.input)))
    suspected = [r for r in records if r.get("ai_relevance") == "suspected_ai"]
    print(f"Categorizing accusing comments on {len(suspected)} suspected-AI posts ...")
    results = heuristic_extraction.run_llm_categorization(suspected, model=args.model)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results_path = output_dir / "categorized.jsonl"
    with open(results_path, "w") as f:
        for result in results:
            f.write(json.dumps(result) + "\n")
    print(f"Wrote categorization results to {results_path}")

    figures = analysis_viz.run_visualizations(records, results, output_dir / "figures")
    for figure in figures:
        print(f"Wrote {figure}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("discover", help="search for candidate art subreddits")
    p.add_argument("--output", default="data/interim/candidate_subreddits.csv")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("collect", help="collect submissions + comments, keep media posts")
    p.add_argument("--source", choices=["zst", "arctic", "pullpush", "jsonl", "praw"],
                   default="zst",
                   help="zst: Academic Torrents dumps (default, offline, no auth); "
                        "arctic/pullpush: no-auth archive APIs (rate-limited, supplemental); "
                        "jsonl: pre-normalized local JSONL; praw: official API (needs creds)")
    p.add_argument("--subreddits", default="config/subreddits.yaml")
    p.add_argument("--dump-dir", help="directory of extracted <Sub>_submissions.zst dumps")
    p.add_argument("--dump", help="path to a pre-normalized local JSONL file (--source jsonl)")
    p.add_argument("--limit", type=int, default=1000,
                   help="max submissions per subreddit (archive/praw sources)")
    p.add_argument("--start", help="inclusive lower date bound, YYYY-MM-DD")
    p.add_argument("--end", help="inclusive upper date bound, YYYY-MM-DD")
    p.add_argument("--output", default="data/raw/submissions.jsonl")
    p.set_defaults(func=cmd_collect)

    p = sub.add_parser("validate", help="smoke-test filters against live posts via public .json")
    p.add_argument("--subreddit", default="DigitalPainting")
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--comments", action="store_true", help="also fetch comments (slower)")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("filter", help="tiered keyword filter; tags suspected_ai posts")
    p.add_argument("--input", required=True)
    p.add_argument("--output", default="data/interim/filtered.jsonl")
    p.set_defaults(func=cmd_filter)

    p = sub.add_parser("clean", help="drop bot comments and >5x duplicated comment bodies")
    p.add_argument("--input", required=True)
    p.add_argument("--output", default="data/processed/clean.jsonl")
    p.set_defaults(func=cmd_clean)

    p = sub.add_parser("analyze", help="GATED: LLM categorization + analysis visuals")
    p.add_argument("--input", required=True, help="cleaned JSONL from the clean stage")
    p.add_argument("--output-dir", default="data/processed/analysis")
    p.add_argument("--model", default="claude-sonnet-5")
    p.add_argument("--i-approve-analysis", action="store_true",
                   help="explicit sign-off that analysis may run over the collected data")
    p.set_defaults(func=cmd_analyze)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
