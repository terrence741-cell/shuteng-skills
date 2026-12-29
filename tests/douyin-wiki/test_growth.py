"""Grow two batches without reading old transcripts or overwriting user notes."""

import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

skill = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
A = "51001"
B = "51002"


def proposal(key=A, quote="每周对齐", kind="topic", title="协作节奏"):
    return dict(
        kind=kind,
        title=title,
        summary="联调时每周对齐",
        points=[dict(source=key, quote=quote, idea="有依赖才需要同步")],
    )


class Growth(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.lib = self.d / "测试"
        self.a = self.ingest(A, "[00:18] 联调时每周对齐\n[00:32] 旧批未引用的私密段落")

    def put(self, data):
        file = self.d / "input.json"
        file.write_text(json.dumps(data), encoding="utf8")
        return file

    def cli(self, *args, fail=False):
        r = subprocess.run(
            [sys.executable, "-IBS", skill / "scripts/wiki.py", "--wiki", self.lib, *args],
            capture_output=True,
            text=True,
            cwd=self.d,
            timeout=15,
        )
        self.assertEqual(r.returncode != 0, fail, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stderr + r.stdout

    def ingest(self, key, text, *args):
        out = self.cli(
            "import",
            self.put([dict(item_id=key, title="测试/" + key, text=text)]),
            "--new-batch",
            *args
        )
        return json.loads(out.splitlines()[-1])["batch"]

    def write(self, b, pages, *extra, fail=False):
        return self.cli("grow", self.put(pages), "--batch", b, *extra, fail=fail)

    def state(self):
        return (self.lib / "wiki.json").read_bytes()

    def test_new_theme_then_second_batch(self):
        p = proposal()
        self.write(self.a, [p])
        before = self.state()
        self.write(self.a, [p])
        self.assertEqual(before, self.state())
        page = next((self.lib / "01-主题").glob("*.md"))
        page.write_text(page.read_text() + "手写备注\n")
        b = self.ingest(B, "[01:26] 稳定时用看板")
        self.assertNotIn("协作节奏", self.cli("map", "--batch", b))
        out = self.cli("map", "--batch", b, "--history")
        self.assertNotIn("私密段落", out)
        old = json.loads(out)[0]
        p = proposal(B, "用看板")
        p.update(
            summary="按依赖决定是否见面",
            disagreement="联调需要会议，稳定时可以异步",
            base=old["base"],
        )
        self.write(b, [p], fail=True)
        self.write(b, [dict(p, base="wrong")], "--history", fail=True)
        self.write(b, [p], "--history")
        self.assertIn("手写备注", page.read_text())
        self.assertIn("联调需要会议", page.read_text())
        self.assertIn("00:18", page.read_text())
        self.assertIn("01:26", page.read_text())
        self.assertNotIn("每周对齐", self.cli("ask", "协作节奏", "--batch", b))
        self.assertIn("用看板", self.cli("ask", "协作节奏", "--all"))
        self.assertIn("已入库 2", self.cli("status", "--all"))
        self.assertEqual(len(list(page.parent.glob("*.md"))), 1)
        self.assertIn("协作节奏", (self.lib / "00-知识地图.md").read_text())
        self.assertEqual(len(list((self.lib / "03-原文").glob("*.md"))), 2)
        self.assertIn("更新", (self.lib / "log.md").read_text())

    def test_invented_quote_stale_batch_and_out_of_scope(self):
        b = self.ingest(B, "[01:26] 稳定时用看板")
        before = self.state()
        for batch, p in [
            (b, proposal()),
            ("empty", proposal()),
            (self.a, proposal(quote="假引文")),
        ]:
            self.write(batch, [p], "--history", fail=True)
        self.cli("map", "--batch", "empty", "--history", fail=True)
        self.assertEqual(before, self.state())
        self.write(self.a, [proposal(), proposal(kind="person", quote="虚构")], fail=True)
        self.assertEqual(before, self.state())

    def test_pause_on_new_revision(self):
        self.write(self.a, [proposal()])
        batch = self.ingest(A, "[00:45] 只在联调时开会", "--replace")
        self.assertNotIn("联调时每周对齐", self.cli("ask", "协作节奏", "--batch", batch))
        self.assertNotIn("联调时每周对齐", (self.lib / "index.html").read_text())
        self.assertIn("待复核", next((self.lib / "01-主题").glob("*.md")).read_text())
        old = json.loads(self.cli("map", "--batch", batch))[0]
        self.assertNotIn("summary", old)
        p = proposal(A, "联调时开会")
        p.update(base=old["base"], summary="联调时开会")
        self.write(batch, [p])
        self.assertIn("00:45", self.cli("ask", "协作节奏", "--batch", batch))

    def test_edited_body_protected(self):
        self.write(self.a, [proposal()])
        page = next((self.lib / "01-主题").glob("*.md"))
        page.write_text("完全手写")
        old = json.loads(self.cli("map", "--batch", self.a))[0]
        msg = self.write(self.a, [dict(proposal(), base=old["base"], summary="新结论")])
        self.assertIn("待合并", msg)
        self.assertEqual(page.read_text(), "完全手写")
        self.assertTrue(any("新结论" in f.read_text() for f in page.parent.glob("*待合并*.md")))
        self.cli("render")
        self.assertEqual(page.read_text(), "完全手写")

    def test_links_and_optional_pages(self):
        p = proposal()
        p["related"] = [dict(kind="insight", title="例外")]
        self.write(self.a, [p], fail=True)
        self.write(self.a, [p, proposal(kind="insight", title="例外")])
        self.assertIn("协作节奏", next((self.lib / "02-洞察").glob("*.md")).read_text())
        self.assertIn("例外", next((self.lib / "01-主题").glob("*.md")).read_text())
        self.assertFalse((self.lib / "04-人物").exists())
        self.assertIn("03-原文", (self.lib / "00-知识地图.md").read_text())

    def test_no_symlink_escape(self):
        bad = self.lib / "01-主题"
        bad.symlink_to(self.d, target_is_directory=True)
        before = self.state()
        self.write(self.a, [proposal()], fail=True)
        self.assertEqual(self.state(), before)
        self.assertFalse(list(self.d.glob("*.md")))

    def test_title_update_reuses_raw_and_recovers_missing_map(self):
        raw = next((self.lib / "03-原文").glob("*.md"))
        raw.write_text(raw.read_text() + "我要保留的内容")
        self.cli("import", "--new-batch", self.put([dict(item_id=A, title="更清楚的标题")]))
        self.assertEqual([raw], list(raw.parent.glob("*.md")))
        self.assertIn("我要保留的内容", raw.read_text())
        self.assertIn("更清楚的标题", raw.read_text())
        self.write(self.a, [proposal()])
        target = self.lib / "00-知识地图.md"
        target.rename(self.d / "另存的地图.md")
        self.write(self.a, [proposal()])
        self.assertTrue(target.exists())

    def test_edited_page_after_invalidation(self):
        self.write(self.a, [proposal()])
        page = next((self.lib / "01-主题").glob("*.md"))
        page.write_text("我的编辑")
        self.cli("mark", A, "unavailable", "--batch", self.a)
        self.assertEqual(page.read_text(), "我的编辑")
        self.assertIn("待合并", (self.lib / "00-知识地图.md").read_text())
        self.assertIn("待复核", next(page.parent.glob("*待合并*.md")).read_text())

    def test_legacy_handwritten_markdown_does_not_block_import(self):
        page = self.lib / "观点库.md"
        page.write_text("保留我")
        self.ingest(B, "新的原稿")
        self.assertEqual(page.read_text(), "保留我")
        self.assertIn(B, json.loads(self.state())["sources"])

    def test_upgrade_includes_card_only_sources_in_map_queue(self):
        point = proposal()["points"][0]
        self.cli(
            "compose",
            self.put([dict(question="怎么协作", answer="先讨论", points=[point])]),
            "--batch",
            self.a,
        )
        self.assertNotIn("每周对齐", self.cli("queue", "--batch", self.a, "--evidence"))
        opts = ["queue", "--batch", self.a, "--for-map", "--evidence"]
        self.assertIn("每周对齐", self.cli(*opts))
        self.write(self.a, [proposal()])
        self.assertNotIn("每周对齐", self.cli(*opts))

    def test_only_explicit_links_no_invented_entities(self):
        scope = self.a
        pages = [
            proposal(kind=k, title=t)
            for k, t in [("person", "讲者甲"), ("tool", "看板"), ("concept", "联调")]
        ]
        self.write(scope, pages)
        self.assertEqual(len(json.loads(self.cli("map", "--batch", scope))), 3)
        for name in ("04-人物", "05-工具", "06-概念"):
            self.assertEqual(len(list((self.lib / name).glob("*.md"))), 1)
