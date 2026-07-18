import json
import sys
from pathlib import Path

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.dump_ingest import (
    iter_subreddit_dump,
    iter_zst_lines,
    normalize_comment,
    normalize_submission,
)


def write_zst(path: Path, objects: list[dict]) -> None:
    payload = "\n".join(json.dumps(o) for o in objects).encode()
    path.write_bytes(zstandard.ZstdCompressor().compress(payload))


def make_dump(tmp_path: Path) -> Path:
    submissions = [
        {"id": "p1", "subreddit": "Art", "title": "My painting", "selftext": "",
         "url": "https://i.redd.it/p1.jpg", "author": "artist1", "created_utc": 1_680_000_000,
         "is_self": False, "num_comments": 2},
        {"id": "p2", "subreddit": "Art", "title": "Old sketch", "selftext": "",
         "url": "https://i.redd.it/p2.png", "author": "artist2", "created_utc": 1_600_000_000,
         "is_self": False, "num_comments": 0},
    ]
    comments = [
        {"id": "c1", "link_id": "t3_p1", "body": "looks AI generated to me",
         "author": "skeptic", "created_utc": 1_680_000_100, "distinguished": None},
        {"id": "c2", "link_id": "t3_p1", "body": "gorgeous!", "author": "fan",
         "created_utc": 1_680_000_200, "distinguished": None},
        {"id": "c3", "link_id": "t3_zz", "body": "orphan comment", "author": "x",
         "created_utc": 1_680_000_300, "distinguished": None},
    ]
    write_zst(tmp_path / "Art_submissions.zst", submissions)
    write_zst(tmp_path / "Art_comments.zst", comments)
    return tmp_path


class TestZstStreaming:
    def test_round_trip(self, tmp_path):
        objects = [{"id": str(i), "body": f"comment {i}"} for i in range(50)]
        write_zst(tmp_path / "x.zst", objects)
        assert list(iter_zst_lines(tmp_path / "x.zst")) == objects

    def test_corrupt_lines_skipped(self, tmp_path):
        payload = b'{"id": "ok"}\nnot json at all\n{"id": "ok2"}'
        (tmp_path / "x.zst").write_bytes(zstandard.ZstdCompressor().compress(payload))
        assert [o["id"] for o in iter_zst_lines(tmp_path / "x.zst")] == ["ok", "ok2"]


class TestDumpJoin:
    def test_comments_joined_by_link_id(self, tmp_path):
        records = list(iter_subreddit_dump(make_dump(tmp_path), "Art"))
        by_id = {r["id"]: r for r in records}
        assert [c["id"] for c in by_id["p1"]["comments"]] == ["c1", "c2"]
        assert by_id["p2"]["comments"] == []

    def test_date_window_filters_submissions(self, tmp_path):
        records = list(iter_subreddit_dump(make_dump(tmp_path), "Art",
                                           start_utc=1_650_000_000))
        assert [r["id"] for r in records] == ["p1"]

    def test_missing_dump_raises(self, tmp_path):
        try:
            list(iter_subreddit_dump(tmp_path, "Nope"))
        except FileNotFoundError as e:
            assert "Nope_submissions.zst" in str(e)
        else:
            raise AssertionError("expected FileNotFoundError")


class TestNormalization:
    def test_submission_defaults(self):
        record = normalize_submission({"id": "x", "author": None, "selftext": None})
        assert record["author"] == "[deleted]"
        assert record["selftext"] == ""
        assert record["is_self"] is False

    def test_comment_link_id_stripped(self):
        comment = normalize_comment({"id": "c", "link_id": "t3_abc", "body": "hi"})
        assert comment["submission_id"] == "abc"
