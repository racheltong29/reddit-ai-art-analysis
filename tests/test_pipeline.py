import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.cleaning import clean_records
from src.data_collection import has_attached_media
from src.keyword_filter import KeywordFilter


def make_record(title="Untitled", selftext="", comments=None, **kwargs):
    record = {
        "id": "abc",
        "subreddit": "Art",
        "title": title,
        "selftext": selftext,
        "url": "https://i.redd.it/abc.jpg",
        "author": "artist1",
        "is_self": False,
        "comments": comments or [],
    }
    record.update(kwargs)
    return record


def make_comment(body, author="user1", cid="c1", distinguished=None):
    return {"id": cid, "submission_id": "abc", "body": body, "author": author,
            "distinguished": distinguished}


class TestMediaFilter:
    def test_image_host_url_is_media(self):
        assert has_attached_media(make_record(url="https://i.redd.it/xyz.png"))

    def test_extension_url_is_media(self):
        assert has_attached_media(make_record(url="https://example.com/pic.webp"))

    def test_self_post_is_not_media(self):
        assert not has_attached_media(make_record(is_self=True, url=""))

    def test_link_post_without_media_is_not_media(self):
        assert not has_attached_media(make_record(url="https://example.com/article"))


class TestKeywordFilter:
    def setup_method(self):
        self.kf = KeywordFilter()

    def test_tool_name_matches(self):
        assert self.kf.matches("I used Midjourney for this")
        assert self.kf.matches("made with stable diffusion v5")

    def test_phrasal_combination_matches(self):
        assert self.kf.matches("this looks AI generated to me")
        assert self.kf.matches("clearly made by a neural network")

    def test_ai_term_without_verb_does_not_match(self):
        assert not self.kf.matches("AI is an interesting topic")

    def test_verb_without_ai_term_does_not_match(self):
        assert not self.kf.matches("I painted this last week")

    def test_distant_terms_do_not_match(self):
        text = "AI " + "word " * 10 + "generated"
        assert not self.kf.matches(text)

    def test_post_hit_tagged_confirmed(self):
        record = make_record(title="My Midjourney experiment")
        tagged = self.kf.tag_record(record)
        assert tagged["ai_relevance"] == "confirmed_ai"

    def test_comment_only_hit_tagged_suspected(self):
        record = make_record(
            title="My new painting",
            comments=[make_comment("this is AI generated, look at the hands", cid="c9")],
        )
        tagged = self.kf.tag_record(record)
        assert tagged["ai_relevance"] == "suspected_ai"
        assert tagged["matching_comment_ids"] == ["c9"]

    def test_no_hit_returns_none(self):
        record = make_record(title="Sunset sketch", comments=[make_comment("lovely colors")])
        assert self.kf.tag_record(record) is None


class TestCleaning:
    def test_duplicate_comments_removed(self):
        boilerplate = "Thank you for your submission! This is an automated message."
        records = [
            make_record(comments=[make_comment(boilerplate, cid=f"d{i}"),
                                  make_comment(f"unique take {i}", cid=f"u{i}")])
            for i in range(7)
        ]
        cleaned = clean_records(records)
        remaining = [c["body"] for r in cleaned for c in r["comments"]]
        assert boilerplate not in remaining
        assert len(remaining) == 7

    def test_six_or_fewer_duplicates_kept(self):
        body = "great work"
        records = [make_record(comments=[make_comment(body, cid=f"k{i}")]) for i in range(5)]
        cleaned = clean_records(records)
        assert sum(len(r["comments"]) for r in cleaned) == 5

    def test_bot_usernames_removed(self):
        record = make_record(comments=[
            make_comment("RemindMe! 2 days", author="RemindMeBot", cid="b1"),
            make_comment("nice piece", author="humanuser", cid="h1"),
        ])
        cleaned = clean_records([record])
        assert [c["id"] for c in cleaned[0]["comments"]] == ["h1"]

    def test_moderator_bot_comment_kept(self):
        record = make_record(comments=[
            make_comment("Post flagged for review as possible AI art.",
                         author="ArtModBot", cid="m1", distinguished="moderator"),
        ])
        cleaned = clean_records([record])
        assert [c["id"] for c in cleaned[0]["comments"]] == ["m1"]


class TestAnalysisHelpers:
    def test_factor_frequencies_counts_categories(self):
        from src.analysis_viz import factor_frequencies

        results = [
            {"categorized": [{"comment_id": "c1", "categories": ["visual_artifact"]},
                             {"comment_id": "c2", "categories": ["visual_artifact", "account_red_flag"]}]},
            {"categorized": None},  # unparseable LLM response
        ]
        counts = factor_frequencies(results)
        assert counts == Counter({"visual_artifact": 2, "account_red_flag": 1})

    def test_term_frequencies_uses_only_accusing_comments(self):
        from src.analysis_viz import term_frequencies

        record = make_record(
            comments=[
                make_comment("those hands look warped, definitely AI generated", cid="c1"),
                make_comment("beautiful colors friend", cid="c2"),
            ],
            ai_relevance="suspected_ai",
            matching_comment_ids=["c1"],
        )
        terms = dict(term_frequencies([record]))
        assert "hands" in terms
        assert "colors" not in terms

    def test_category_matrix_shape(self):
        from src.analysis_viz import CATEGORIES, category_matrix

        results = [
            {"categorized": [{"comment_id": "c1", "categories": ["style_deviation"]}]},
            {"categorized": [{"comment_id": "c2", "categories": ["other"]}]},
        ]
        matrix = category_matrix(results)
        assert matrix.shape == (2, len(CATEGORIES))
        assert matrix.sum() == 2
