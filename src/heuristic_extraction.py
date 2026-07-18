"""Stage 5 (gated): categorize the reasons behind "suspected AI" accusations.

This module only builds prompts and, if explicitly invoked, sends them to an LLM. It is not
wired into the default pipeline run — `scripts/run_pipeline.py analyze` requires
`--i-approve-analysis` before it will call `run_llm_categorization`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "prompts" / "heuristic_extraction_prompt.md"

CATEGORIES = ("visual_artifact", "style_deviation", "account_red_flag", "other")


def accusing_comments_for_record(record: dict) -> list[dict]:
    """The comments that triggered the keyword match on a suspected_ai record."""
    matching_ids = set(record.get("matching_comment_ids", []))
    return [c for c in record.get("comments", []) if c["id"] in matching_ids]


def build_prompt(record: dict) -> str:
    template = PROMPT_TEMPLATE_PATH.read_text()
    comments = accusing_comments_for_record(record)
    comments_block = "\n".join(f"- [{c['id']}] {c['body']}" for c in comments)
    return (
        template.replace("{{post_title}}", record.get("title", ""))
        .replace("{{subreddit}}", record.get("subreddit", ""))
        .replace("{{accusing_comments}}", comments_block or "(none)")
    )


def run_llm_categorization(records: Iterable[dict], model: str = "claude-sonnet-5") -> list[dict]:
    """Sends one categorization request per suspected_ai record to the Anthropic API.

    Only call this after explicit human approval to run analysis over the collected data.
    """
    import anthropic

    client = anthropic.Anthropic()
    results = []
    for record in records:
        if record.get("ai_relevance") != "suspected_ai":
            continue
        prompt = build_prompt(record)
        response = client.messages.create(
            model=model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        results.append({"submission_id": record["id"], "raw_response": text, "categorized": _safe_parse(text)})
    return results


def _safe_parse(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None
