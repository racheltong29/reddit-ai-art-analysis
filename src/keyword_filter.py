"""Stage 3: multi-tier keyword filtering for AI-generation discussion.

Tier 1 (tool names) and tier 2 (AI-term + creation-verb phrasal combinations) are checked
against the submission's title/selftext and, separately, against each comment body. A post
that only matches within its comments (not the submission itself) is tagged `suspected_ai`
rather than `confirmed_ai`, per the study design — that represents community-driven
skepticism rather than artist disclosure.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Iterator

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "keywords.yaml"

# Max words between an AI term and a creation verb for a phrasal match to count.
PHRASE_WINDOW = 5


def load_keyword_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def _compile_tool_pattern(tools: list[str]) -> re.Pattern:
    alternation = "|".join(re.escape(t) for t in tools)
    return re.compile(rf"\b(?:{alternation})\b", re.IGNORECASE)


def _compile_term_pattern(terms: list[str]) -> re.Pattern:
    alternation = "|".join(terms)  # entries may already contain regex escapes (e.g. A\.I\.)
    return re.compile(rf"\b(?:{alternation})\b", re.IGNORECASE)


class KeywordFilter:
    def __init__(self, config: dict | None = None):
        config = config or load_keyword_config()
        self.tool_pattern = _compile_tool_pattern(config["tools"])
        self.ai_term_pattern = _compile_term_pattern(config["ai_terms"])
        self.verb_pattern = _compile_term_pattern(config["creation_verbs"])

    @staticmethod
    def _word_positions(pattern: re.Pattern, text: str) -> list[int]:
        # Word index of each match start, so multi-word terms ("Neural Network") count
        # as a single position.
        return [len(text[: m.start()].split()) for m in pattern.finditer(text)]

    def _has_phrasal_match(self, text: str) -> bool:
        ai_positions = self._word_positions(self.ai_term_pattern, text)
        if not ai_positions:
            return False
        verb_positions = self._word_positions(self.verb_pattern, text)
        if not verb_positions:
            return False
        return any(abs(a - v) <= PHRASE_WINDOW for a in ai_positions for v in verb_positions)

    def matches(self, text: str) -> bool:
        if not text:
            return False
        if self.tool_pattern.search(text):
            return True
        return self._has_phrasal_match(text)

    def tag_record(self, record: dict) -> dict | None:
        """Returns a tagged copy of the record, or None if nothing matched.

        Adds `ai_relevance`: "confirmed_ai" (post itself mentions AI generation),
        "suspected_ai" (only comments do), or omits the record entirely if no match.
        """
        post_text = f"{record.get('title', '')} {record.get('selftext', '')}"
        post_hit = self.matches(post_text)

        matching_comments = [c for c in record.get("comments", []) if self.matches(c.get("body", ""))]
        comment_hit = bool(matching_comments)

        if not post_hit and not comment_hit:
            return None

        tagged = dict(record)
        tagged["ai_relevance"] = "confirmed_ai" if post_hit else "suspected_ai"
        tagged["matching_comment_ids"] = [c["id"] for c in matching_comments]
        return tagged

    def filter_records(self, records: Iterable[dict]) -> Iterator[dict]:
        for record in records:
            tagged = self.tag_record(record)
            if tagged is not None:
                yield tagged
