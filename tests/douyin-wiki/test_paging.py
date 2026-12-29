"""Isolated CLI responses only. No real accounts, media or external calls."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

SKILL = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(SKILL / "scripts"))
import sync


IDS = [str(7300000000000000000 + i) for i in range(110)]
CURSOR = 1760000000000000


def page(ids, more=False, cursor=None, items=None):
    data = dict(ItemIds=ids, HasMore=more, Items=items or [])
    if cursor is not None:
        data["Cursor"] = cursor
    return dict(ok=True, data=dict(err_no=0, data=data))


class Paging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / "wiki"
        self.calls = []
        self.output = io.StringIO()

    def run_sync(self, pages, count=50, extra=(), switch_after=None):
        self.calls.clear()
        self.output = io.StringIO()
        argv = ["sync", "--wiki", str(self.lib), "--live", "--bind-account", *extra]
        if count is not None:
            argv += ["--count", str(count)]

        def cli(*args):
            if args == ("auth", "status"):
                key = "changed" if len(self.calls) == switch_after else "original"
                return dict(ok=True, data=dict(logged_in=True, open_id=key))
            self.assertEqual(args[:2], ("user", "favorites"))
            self.calls.append(dict(zip(args[2::2], args[3::2])))
            return pages[len(self.calls) - 1]

        with patch.object(sys, "argv", argv), patch.object(
            sync, "command", side_effect=cli
        ), contextlib.redirect_stdout(self.output):
            sync.main()
        return json.loads(self.output.getvalue().splitlines()[-1])

    def test_fifty_two_pages_one_receipt_and_replay(self):
        pages = [page(IDS[:30], True, str(CURSOR)), page(IDS[30:50])]
        r = self.run_sync(pages)
        self.assertEqual(
            self.calls, [{"--count": "30"}, {"--count": "20", "--max-time": str(CURSOR)}]
        )
        self.assertEqual(r["ids"], IDS[:50])
        self.assertEqual(r["pages"], 2)
        self.assertFalse(r["partial"])
        before = (self.lib / "wiki.json").read_bytes()
        self.assertEqual(r, self.run_sync(pages))
        self.assertEqual(before, (self.lib / "wiki.json").read_bytes())

    def test_date_window_lower_bound_across_pages(self):
        day, zone = "2026-11-01", "America/New_York"
        low, high = sync.window(day, ZoneInfo(zone))
        self.assertEqual(high - low, 25 * 3600 * 1_000_000)
        cursors = [high, high - 5, high - 10, low + 1]
        pages = [page(IDS[30 * i : 30 * (i + 1)], True, cursors[i + 1]) for i in range(3)]
        pages.append(page(IDS[90:100], True, low))
        r = self.run_sync(pages, 100, ("--date", day, "--timezone", zone))
        self.assertEqual([c["--count"] for c in self.calls], ["30", "30", "30", "10"])
        self.assertEqual([c["--max-time"] for c in self.calls], list(map(str, cursors)))
        self.assertTrue(all(c["--min-time"] == str(low) for c in self.calls))
        self.assertEqual(len(r["ids"]), 100)
        self.assertTrue(r["partial"])

    def test_overlapping_and_filtered_pages_respect_request_budget(self):
        pages = [page(IDS[:28], True, CURSOR), page(IDS[26:46], True, CURSOR - 1)]
        r = self.run_sync(pages)
        self.assertEqual(r["ids"], IDS[:46])
        self.assertTrue(r["partial"])
        self.assertEqual(sum(int(c["--count"]) for c in self.calls), 50)

    def test_missing_stalled_or_unsafe_cursor(self):
        for cursor in (None, 0, -1, True, ["bad"], "1.5", "9" * 40):
            with self.subTest(cursor=cursor):
                result = self.run_sync([page(IDS[:20], True, cursor)])
                self.assertEqual(result["ids"], IDS[:20])
                self.assertTrue(result["partial"])
                self.assertIn("游标", self.output.getvalue())
        for cursor in (CURSOR, CURSOR + 10):
            result = self.run_sync(
                [page(IDS[:30], True, CURSOR), page(IDS[30:60], True, cursor)], 90
            )
            self.assertEqual(result["pages"], 2)
            self.assertTrue(result["partial"])
            self.assertIn("游标", self.output.getvalue())

    def test_empty_or_no_progress_does_not_read_more(self):
        r = self.run_sync([page([], True, CURSOR)])
        self.assertEqual((r["ids"], r["batch"], r["partial"]), ([], "empty", True))
        r = self.run_sync([page(IDS[:30], True, CURSOR), page(IDS[:30], True, CURSOR - 1)], 100)
        self.assertEqual(r["ids"], IDS[:30])
        self.assertTrue(r["partial"])

    def test_late_failure_or_account_change_no_partial_sources_saved(self):
        self.run_sync([page(IDS[90:91])], 1)
        previous = (self.lib / "wiki.json").read_bytes()
        for second, switch in [(dict(ok=False), None), (page(IDS[30:50]), 2)]:
            with self.assertRaises(sync.Problem):
                self.run_sync([page(IDS[:30], True, CURSOR), second], switch_after=switch)
            self.assertEqual((self.lib / "wiki.json").read_bytes(), previous)
            self.assertNotIn('"batch"', self.output.getvalue())
            self.assertFalse((self.lib / ".wiki-lock").exists())

    def test_default_single_page_and_bad_count(self):
        r = self.run_sync([page(IDS[:5], True, CURSOR)], None)
        self.assertEqual(self.calls, [{"--count": "10"}])
        self.assertTrue(r["partial"])
        for n in (0, 101):
            with self.assertRaises(sync.Problem):
                self.run_sync([], n)
            self.assertEqual(self.calls, [])

    def test_overfull_page_limits_before_dedup(self):
        r = self.run_sync([page([IDS[0], IDS[0], IDS[1]])], 2)
        self.assertEqual(r["ids"], IDS[:1])
        self.assertTrue(r["partial"])

    def test_repeat_can_supply_missing_text_only_on_its_own_page(self):
        def item(k):
            return {"ItemInfo": {"BaseInfo": {"Id": k, "HighQualityText": "可信原文"}}}

        r = self.run_sync(
            [page(IDS[:30], True, CURSOR), page(IDS[29:49], items=[item(IDS[29]), item(IDS[0])])]
        )
        db = sync.wiki.load(self.lib)
        self.assertEqual(len(r["ids"]), 49)
        self.assertTrue(db["sources"][IDS[29]]["cues"])
        self.assertFalse(db["sources"][IDS[0]]["cues"])

    def test_offline_single_response_no_external_query(self):
        src = self.root / "offline.json"
        src.write_text(json.dumps(page(IDS[:50], True, CURSOR)), encoding="utf8")
        argv = ["sync", "--wiki", str(self.lib), "--response", str(src), "--count", "50"]
        with patch.object(sys, "argv", argv), patch.object(
            sync, "command"
        ) as cli, contextlib.redirect_stdout(self.output):
            sync.main()
            cli.assert_not_called()
        r = json.loads(self.output.getvalue().splitlines()[-1])
        self.assertEqual((r["ids"], r["pages"], r["partial"]), (IDS[:50], 1, True))
