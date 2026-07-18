# Reddit AI Art Analysis

Carnegie Mellon research study on what influences people to deem an artwork as AI-generated.
This repository implements the data collection pipeline: discovering relevant art subreddits,
ingesting posts/comments, filtering for AI-relevant discussion, cleaning out automated noise,
and preparing "Suspected AI post" threads for heuristic categorization (LLM-assisted or human
coded).

**Analysis of collected data does not run automatically.** The pipeline stops after producing
cleaned, filtered data and a review sample. Running the heuristic-extraction step against real
data requires explicit approval — see [Approval gate](#approval-gate) below.

## Pipeline stages

1. **Subreddit discovery** (`src/subreddit_discovery.py`) — combines a manually curated seed
   list (`config/subreddits.yaml`) with PRAW keyword search, and provides a sampler to pull
   recent posts from a candidate subreddit for manual review.
2. **Data collection** — offline-first, no Reddit API application required:
   * `src/dump_ingest.py` (default, `--source zst`) — streams the Academic Torrents
     per-subreddit dumps (Watchful1's `<Sub>_submissions.zst` / `<Sub>_comments.zst`
     Zstandard NDJSON files), joins comments to submissions via `link_id`, and applies the
     `--start`/`--end` date window. Zero rate limits; bulk history lives here.
   * `src/archive_api.py` (`--source arctic` / `--source pullpush`) — no-auth clients for
     the volunteer-run Pushshift-ecosystem mirrors, for supplemental pulls and edge cases.
     Built-in rate limiter (~1000 req/hr) that should not be loosened; expect periodic
     downtime.
   * `src/public_json.py` (`validate` command) — the unauthenticated `.json`-suffix trick
     on public Reddit URLs, recent-feed only, used purely to smoke-test the filter logic
     against live posts.
   * `src/data_collection.py` (`--source praw`) — the original authenticated PRAW path,
     kept as an optional fallback for contemporary collection.
   All sources converge on one record shape and pass through the media filter
   (image/video/gallery), since discussion needs to be tied to a specific artwork.
3. **Keyword filtering** (`src/keyword_filter.py`) — tiered filter over titles, selftext, and
   comments: tool-name keywords, and phrasal combinations of AI-related nouns with creation
   verbs. Posts that only match in comments (not the post itself) are tagged
   `suspected_ai` — community-driven skepticism rather than artist disclosure.
4. **Cleaning** (`src/cleaning.py`) — drops comments that repeat identically more than 5 times
   across subreddits (bot/spam boilerplate), and filters commenters with "bot" in their
   username, while preserving comments distinguished as moderator posts.
5. **Heuristic extraction** (`src/heuristic_extraction.py`, `prompts/heuristic_extraction_prompt.md`)
   — for each suspected-AI post, gathers the accusing comments and builds a categorization
   prompt (visual artifacts / style deviations / account red flags) for an LLM or human coder.
   This stage is **not** invoked by the default pipeline run.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

No Reddit credentials are needed for the default workflow. Optional extras in `.env`
(see `.env.example`): PRAW credentials only if you use `--source praw`; `ANTHROPIC_API_KEY`
only for the (separately gated) heuristic-extraction stage.

## Getting the data

1. Download the per-subreddit dump torrents from Academic Torrents (the `subreddits`
   collections compiled by u/Watchful1, covering 2005 through the collection's end date)
   with any torrent client. You only need the `<Sub>_submissions.zst` and
   `<Sub>_comments.zst` pairs for the subreddits in `config/subreddits.yaml`.
2. Place the `.zst` files (no further extraction needed — the pipeline streams them) in a
   directory, e.g. `data/dumps/`. Missing subreddits are warned about and skipped, so you
   can download incrementally.

## Running the pipeline

```
[Academic Torrents dumps / Arctic Shift / PullPush]
        │  collect (--source zst | arctic | pullpush)   ← streams .zst, joins comments,
        ▼                                                  keeps media posts only
[data/raw/submissions.jsonl]
        │  filter                                       ← tool names + AI-term/verb pairs;
        ▼                                                  comment-only hits → suspected_ai
[data/interim/filtered.jsonl]
        │  clean                                        ← bot + duplicate comment removal
        ▼
[data/processed/clean.jsonl]
        │  analyze --i-approve-analysis (GATED)         ← LLM categorization + figures
        ▼
[data/processed/analysis/]
```

```bash
# optional: sanity-check filter logic against live posts (public .json, no auth)
python scripts/run_pipeline.py validate --subreddit DigitalPainting

# optional: expand the seed list via PRAW keyword search (the one stage needing creds)
python scripts/run_pipeline.py discover --output data/interim/candidate_subreddits.csv

python scripts/run_pipeline.py collect --source zst --dump-dir data/dumps \
    --start 2020-01-01 --end 2023-12-31 --output data/raw/submissions.jsonl
python scripts/run_pipeline.py filter --input data/raw/submissions.jsonl \
    --output data/interim/filtered.jsonl
python scripts/run_pipeline.py clean --input data/interim/filtered.jsonl \
    --output data/processed/clean.jsonl
```

Each stage is a pure function over JSONL records, so it can also be imported and used directly
from `src/`.

## Approval gate

The heuristic-extraction stage (`scripts/run_pipeline.py analyze`) refuses to run unless called
with `--i-approve-analysis`, and only ever operates on `suspected_ai`-tagged posts produced by
the `clean` stage. This mirrors the study plan: build and review the filtered dataset first,
then get explicit sign-off before running any LLM categorization over it.

## Inclusion / exclusion criteria

* Include: communities focused on visual art, general or genre-specific.
* Exclude: subreddits focused strictly on video, memes, or nudity.
* Exclude: dedicated AI-art subreddits (e.g. `r/aiArt`), to keep the sample centered on organic
  art communities rather than venues where AI origin is already disclosed by convention.

See `config/subreddits.yaml` for the current seed list and exclusion notes.
