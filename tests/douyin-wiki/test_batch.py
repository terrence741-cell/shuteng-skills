"""Regression checks for selected-only processing. No live client or real media."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(SKILL / "scripts"))
import sync

OLD, NEW = "70000000001", "70000000002"


def card(key, question="怎么验收"):
    return dict(
        question=question,
        answer="先看样稿",
        points=[dict(source=key, quote="核对样稿", idea="提前核对")],
    )


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / "私有库"
        self.file = self.root / "input.json"

    def put(self, data):
        self.file.write_text(json.dumps(data), encoding="utf8")
        return self.file

    def cli(self, *args, script="wiki", fail=False):
        result = subprocess.run(
            [
                sys.executable,
                "-IBS",
                str(SKILL / "scripts" / (script + ".py")),
                "--wiki",
                str(self.lib),
                *args,
            ],
            cwd=self.root,
            env={"HOME": str(self.root), "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            timeout=10,
        )
        out = result.stdout + result.stderr
        self.assertNotIn("Traceback", out)
        self.assertEqual(result.returncode != 0, fail, out)
        return out

    def receipt(self, output, ids):
        row = json.loads(output.splitlines()[-1])
        self.assertEqual(row["ids"], ids)
        self.assertTrue(row["batch"])
        return row["batch"]

    def seed(self):
        return self.receipt(
            self.cli(
                "import", self.put([dict(item_id=OLD, title="旧标题", text="旧库独有，核对样稿")])
            ),
            [OLD],
        )

    def fetch(self, ids, *args):
        raw = self.put({"err_no": 0, "data": {"ItemIds": ids}})
        return self.cli("--response", raw, *args, script="sync")

    def test_old_pending_today_one(self):
        self.seed()
        (self.root / (NEW + ".txt")).write_text("[02:17] 今天核对样稿", encoding="utf8")
        result = self.fetch([NEW, OLD], "--count", "1", "--captions", self.root)
        self.assertNotIn(OLD, result)
        batch = self.receipt(result, [NEW])
        queue = self.cli("queue", "--evidence", "--limit", "1", "--batch", batch)
        self.assertIn("02:17 今天核对样稿", queue)
        for text in (OLD, "旧库独有", "旧标题", "还有待处理"):
            self.assertNotIn(text, queue)
        self.assertIn("待提炼 1", queue)
        self.assertNotIn("旧库独有", self.cli("ask", "样稿", "--batch", batch))
        self.cli("source", OLD, "--batch", batch, fail=True)
        self.cli("queue", "--evidence", fail=True)
        self.cli("queue", "--evidence", "--batch", "", fail=True)
        self.cli("queue", "--evidence", "--all", "--batch", batch, fail=True)
        self.assertIn("旧库独有", self.cli("queue", "--all", "--evidence"))

    def test_empty_batch_never_reopens_previous_queue(self):
        for existing in (False, True):
            if existing:
                self.seed()
            p = self.lib / "wiki.json"
            before = p.read_bytes() if existing else None
            batch = self.receipt(self.fetch([]), [])
            for args in (("queue", "--evidence"), ("topics",), ("ask", "样稿"), ("status",)):
                out = self.cli(*args, "--batch", batch)
                self.assertNotIn("旧", out)
                self.assertNotIn(OLD, out)
            self.cli("import", self.put([dict(item_id=OLD)]), "--batch", batch, fail=True)
            self.cli("compose", self.put([card(OLD)]), "--batch", batch, fail=True)
            self.assertEqual(p.read_bytes() if p.exists() else None, before)

    def test_supplement_and_compose_are_atomic(self):
        self.seed()
        batch = self.receipt(self.fetch([NEW, NEW]), [NEW])
        p = self.lib / "wiki.json"
        before = p.read_bytes()
        rows = [
            dict(item_id=NEW, text="[02:17] 今天核对样稿"),
            dict(item_id=OLD, file="不应读取.txt"),
        ]
        error = self.cli("import", self.put(rows), "--batch", batch, fail=True)
        self.assertIn("批次", error)
        self.assertEqual(p.read_bytes(), before)
        fresh = self.receipt(self.cli("import", self.file, "--batch", batch, "--pick", NEW), [NEW])
        self.cli("queue", "--batch", batch, "--evidence", fail=True)
        before = p.read_bytes()
        self.cli("compose", self.put([card(NEW), card(OLD, "另一题")]), "--batch", fresh, fail=True)
        self.assertEqual(p.read_bytes(), before)
        self.cli("compose", self.put([card(NEW)]), "--batch", fresh)
        self.assertIn("02:17", self.cli("ask", "怎么验收", "--batch", fresh))
        self.assertIn("已入库 1", self.cli("status", "--batch", fresh))
        self.assertNotIn("今天核对", self.cli("queue", "--evidence", "--batch", fresh))

    def test_mixed_card_cannot_leak_or_be_overwritten(self):
        self.seed()
        batch = self.receipt(
            self.cli("import", "--new-batch", self.put([dict(item_id=NEW, text="今天核对样稿")])),
            [NEW],
        )
        mixed = card(NEW, "旧库私有问题")
        mixed["points"].extend(card(OLD)["points"])
        self.cli("compose", self.put([mixed]), "--all")
        for cmd in (("topics",), ("ask", "旧库"), ("status",), ("queue", "--evidence")):
            out = self.cli(*cmd, "--batch", batch)
            self.assertNotIn("旧库", out)
            self.assertNotIn(OLD, out)
        self.cli(
            "compose",
            self.put([card(NEW, "旧库私有问题")]),
            "--batch",
            batch,
            "--replace",
            fail=True,
        )
        self.cli("mark", OLD, "unavailable", "--all")
        self.assertNotIn("旧库", self.cli("queue", "--evidence", "--batch", batch))

    def test_batch_is_library_bound_and_no_implicit_latest(self):
        first = self.seed()
        self.fetch([NEW])
        self.assertIn("旧库独有", self.cli("queue", "--evidence", "--batch", first))
        self.lib = self.root / "另一库"
        self.assertNotEqual(first, self.seed())
        self.cli("queue", "--batch", first, "--evidence", fail=True)

    def test_partial_supplements_keep_scope_and_require_explicit_choice(self):
        batch = self.receipt(self.fetch([OLD, NEW]), [OLD, NEW])
        for key in (OLD, NEW):
            rows = self.put([dict(item_id=key, text="核对样稿" + key)])
            self.cli("import", rows, fail=True)
            out = self.cli("import", rows, "--batch", batch)
            batch = self.receipt(out, [OLD, NEW])
            self.assertEqual(json.loads(out.splitlines()[-1])["imported"], [key])
        self.assertIn("待提炼 2", self.cli("queue", "--batch", batch))
        self.cli("queue", "--batch", "empty", "--batch", batch, "--evidence", fail=True)
        self.cli("queue", "--a", "--evidence", fail=True)
        narrow = self.cli("import", self.put([dict(item_id=NEW)]), "--new-batch")
        self.receipt(narrow, [NEW])

    def test_manual_then_yesterday_same_account_replay(self):
        self.seed()
        (self.root / (NEW + ".txt")).write_text("[02:17] 今天核对样稿", encoding="utf8")
        status = {"ok": True, "data": {"logged_in": True, "open_id": "owner-a"}}
        data = {"ok": True, "data": {"err_no": 0, "data": {"ItemIds": [NEW]}}}

        def run(*extra):
            argv = [
                "sync",
                "--live",
                "--wiki",
                str(self.lib),
                "--count",
                "1",
                "--captions",
                str(self.root),
                *extra,
            ]
            out = io.StringIO()
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), patch.object(
                sync, "command", side_effect=lambda *a: status if a[0] == "auth" else data
            ) as client:
                sync.main()
                if "--yesterday" in extra:
                    self.assertIn("--min-time", client.call_args_list[1].args)
            return self.receipt(out.getvalue(), [NEW])

        batch = run("--bind-account")
        self.assertNotIn(OLD, self.cli("queue", "--evidence", "--batch", batch))
        self.cli("compose", self.put([card(NEW)]), "--batch", batch)
        before = (self.lib / "wiki.json").read_bytes()
        daily = ("--yesterday", "--timezone", "UTC")
        self.assertEqual(run(*daily), batch)
        self.assertIn("02:17", self.cli("ask", "验收", "--batch", batch))
        self.assertNotIn("样稿", self.cli("queue", "--evidence", "--batch", batch))
        status["data"]["open_id"] = "owner-b"
        with self.assertRaises(sync.Problem):
            run(*daily)
        self.assertEqual((self.lib / "wiki.json").read_bytes(), before)

    def test_retry_after_interrupted_view_update(self):
        self.seed()
        original = os.replace

        def interrupt(src, dst):
            if Path(dst).name == "观点库.md":
                raise OSError("simulated interruption")
            original(src, dst)

        raw = self.put({"err_no": 0, "data": {"ItemIds": [NEW]}})
        argv = ["sync", "--wiki", str(self.lib), "--response", str(raw)]
        with patch.object(sys, "argv", argv), patch.object(os, "replace", side_effect=interrupt):
            with self.assertRaises(OSError):
                sync.main()
        self.receipt(self.fetch([NEW]), [NEW])
        for name in ("观点库.md", "index.html"):
            self.assertIn(NEW, (self.lib / name).read_text(encoding="utf8"))
        (self.lib / "index.html").write_text("手写批注", encoding="utf8")
        self.cli("render", fail=True)
        self.assertEqual((self.lib / "index.html").read_text(encoding="utf8"), "手写批注")
