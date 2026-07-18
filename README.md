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
2. **Data collection** (`src/data_collection.py`) — pulls submissions (and their comments) for
   a subreddit/date range via PRAW, or loads a local historical dump (e.g. an Academic
   Torrents/Pushshift-derived JSONL export), then filters to submissions with attached media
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
cp .env.example .env  # fill in Reddit API credentials
```

Reddit API credentials (from https://www.reddit.com/prefs/apps) are required for live
collection via PRAW:

```
REDDIT_CLIENT_ID=...
REDDIT_CLIENT_SECRET=...
REDDIT_USER_AGENT=cmu-ai-art-study/0.1 by <reddit_username>
```

An `ANTHROPIC_API_KEY` is only needed for the (separately gated) heuristic-extraction stage.

## Running the pipeline

```bash
python scripts/run_pipeline.py discover --output data/interim/candidate_subreddits.csv
python scripts/run_pipeline.py collect --subreddits config/subreddits.yaml \
    --start 2023-01-01 --end 2023-12-31 --output data/raw/submissions.jsonl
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
