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


def cmd_collect(args) -> None:
    output = Path(args.output)
    if args.dump:
        records = data_collection.load_historical_dump(Path(args.dump))
    else:
        config = subreddit_discovery.load_config(Path(args.subreddits))
        names = [entry["name"] for entry in config["include"]]

        def _iter():
            for name in names:
                print(f"Collecting r/{name} ...")
                yield from data_collection.collect_live(name, limit=args.limit)

        records = _iter()
    count = data_collection.write_jsonl(data_collection.filter_media_posts(records), output)
    print(f"Wrote {count} media-attached submissions to {output}.")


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
    p.add_argument("--subreddits", default="config/subreddits.yaml")
    p.add_argument("--dump", help="path to a local historical JSONL dump instead of live PRAW")
    p.add_argument("--limit", type=int, default=1000, help="submissions per subreddit (live mode)")
    p.add_argument("--start", help="informational date bound for live collection logs")
    p.add_argument("--end", help="informational date bound for live collection logs")
    p.add_argument("--output", default="data/raw/submissions.jsonl")
    p.set_defaults(func=cmd_collect)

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
