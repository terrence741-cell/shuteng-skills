"""Black-box tests, no client, credentials or network required."""

import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

SKILL = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
CLI = SKILL / "scripts/wiki.py"
U = "https://www.douyin.com/video/7890123456789101112"


class Wiki(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix="空白 用户 ")
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        self.lib = self.d / "我的观点库"

    def cli(self, *args, fail=False):
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(CLI), "--wiki", str(self.lib), *map(str, args)],
            cwd=self.d,
            env={"HOME": str(self.d), "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(r.returncode != 0, fail, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout + r.stderr

    def put(self, x, name="清单.json"):
        p = self.d / name
        p.write_text(json.dumps(x, ensure_ascii=False), encoding="utf8")
        return p

    def state(self):
        return json.loads((self.lib / "wiki.json").read_text(encoding="utf8"))

    def demo(self):
        self.cli("demo")

    def test_replay(self):
        self.demo()
        before = self.state()
        self.assertEqual(len(before["sources"]), 3)
        self.assertGreaterEqual(len(before["cards"]), 2)
        self.demo()
        self.assertEqual(self.state(), before)
        a = self.cli("ask", "怎么把活派给同事，少一点返工？")
        self.assertIn("02:17", a)
        self.assertIn("验收", a)
        self.assertIn("样稿", a)
        self.assertIn("没有", self.cli("ask", "火星天气预报"))

    def test_queue_and_refresh(self):
        raw = self.d / "收藏.txt"
        raw.write_text(
            "某人分享 " + U + "?x=PRIVATE\n" + U + "/\nhttps://v.douyin.com/aaBb12/\n",
            encoding="utf8",
        )
        self.cli("import", raw)
        self.assertEqual(len(self.state()["sources"]), 2)
        self.assertNotIn("PRIVATE", str(self.state()))
        self.assertIn("待补", self.cli("status", "--all"))
        self.cli(
            "import", "--new-batch", self.put([{"url": U, "text": "采购需要核对交期和样品。"}])
        )
        self.assertIn("无时间", self.cli("ask", "--all", "采购交期"))
        self.cli("import", "--new-batch", raw)
        self.assertIn("采购", self.cli("ask", "--all", "交期"))

    def test_invalid(self):
        self.cli(
            "import", self.put([{"url": "https://douyin.com.evil.invalid/video/123"}]), fail=True
        )
        (self.d / "bad.srt").write_text("1\n00:02:17,000 --> 00:00:01,000\n坏", encoding="utf8")
        self.cli("import", self.put([{"url": U, "file": "bad.srt"}]), fail=True)
        self.cli("import", self.put([{"url": U, "file": "../bad.srt"}]), fail=True)

    def test_source_lost(self):
        self.demo()
        self.cli("mark", "sample-a", "unavailable")
        self.assertNotIn("02:17", self.cli("ask", "派活"))
        self.assertIn("失效", self.cli("status"))
        self.cli("mark", "sample-a", "active")
        self.assertIn("02:17", self.cli("ask", "派活"))

    def test_wrong_quote(self):
        self.demo()
        before = self.state()
        card = next(iter(before["cards"].values()))
        card["points"][0]["quote"] = "原文不存在的内容"
        self.cli("compose", self.put([card]), fail=True)
        self.assertNotIn("原文不存在", str(self.state()))

    def test_update(self):
        self.cli("import", self.put([{"url": U, "text": "授权要说明交付标准。"}]))
        key = next(iter(self.state()["sources"]))
        self.cli(
            "compose",
            "--all",
            self.put(
                [
                    dict(
                        question="如何说明交付标准",
                        answer="先明确验收口径",
                        points=[dict(source=key, quote="授权要说明交付标准。", idea="先说标准")],
                    )
                ]
            ),
        )
        edited = self.put([{"url": U, "text": "已经修正为确认预算。"}])
        self.cli("import", "--new-batch", edited, fail=True)
        self.cli("import", "--new-batch", edited, "--replace")
        self.assertNotIn("先明确验收口径", self.cli("ask", "--all", "交付标准"))
        self.assertIn("待复核", self.cli("status", "--all"))

    def test_unknown_timing_and_xss(self):
        self.cli(
            "import",
            self.put([{"url": U, "title": "</script><img onerror=bad>", "text": "原文未标注时间"}]),
        )
        self.assertNotIn("</script><img", (self.lib / "index.html").read_text())
        self.assertNotIn("00:00", self.cli("ask", "--all", "原文"))

    def test_no_overwrite(self):
        self.lib.mkdir()
        (self.lib / "index.html").write_text("原笔记")
        self.cli("demo", fail=True)
        self.assertEqual((self.lib / "index.html").read_text(), "原笔记")

    def test_same_id_different_link(self):
        self.cli("import", self.put([{"url": U, "text": "任务的验收条件"}]))
        self.cli(
            "import",
            "--new-batch",
            self.put([{"url": U.replace("www.", ""), "text": "任务的验收条件"}]),
        )
        self.assertEqual(len(self.state()["sources"]), 1)

    def test_pick(self):
        other = "6789012345678910123"
        f = self.put([{"url": U, "text": "选入这条"}, {"item_id": other, "file": "不应读取.srt"}])
        self.cli("import", f, "--pick", U.split("/")[-1])
        self.assertEqual(len(self.state()["sources"]), 1)
        self.cli("import", f, "--new-batch", "--pick", "123450000000", fail=True)
        self.assertNotIn(other, str(self.state()))

    def test_cross_duplicate(self):
        f = self.put(
            [
                {"url": U, "text": "重复的原话"},
                {"item_id": "61234567890", "text": "[02:17] 重复的原话"},
            ]
        )
        self.cli("import", f)
        self.assertIn("同文待核", self.cli("status", "--all"))
        card = dict(
            question="证据有几个",
            answer="分别核对",
            points=[
                dict(source=k, quote="重复的原话", idea="应当核对") for k in self.state()["sources"]
            ],
        )
        self.cli("compose", "--all", self.put([card]), fail=True)

    def test_manual_edits(self):
        self.demo()
        (self.lib / "观点库.md").write_text("人工批注", encoding="utf8")
        self.cli("mark", "sample-a", "unavailable", fail=True)
        self.assertTrue(self.state()["sources"]["sample-a"]["available"])

    def test_repeated_quote(self):
        self.cli("import", self.put([{"url": U, "text": "[00:13] 好好复盘\n[05:05] 好好复盘"}]))
        p = dict(source=U.split("/")[-1], quote="好好复盘", idea="注意节奏")
        card = dict(question="怎么复盘", answer="先核对", points=[p])
        self.cli("compose", "--all", self.put([card]), fail=True)
        p["cue"] = 2
        self.cli("compose", "--all", self.put([card]))
        self.assertIn("05:05", self.cli("ask", "--all", "怎么复盘"))

    def test_mixed(self):
        self.cli("import", self.put([dict(url=U, text="说明\n01:12 新员工跟班\n[01:18] 做一遍")]))
        self.assertIn("01:12", self.cli("ask", "--all", "新员工"))
        self.assertIn("没有匹配", self.cli("ask", "--all", "老员工"))
        self.assertIn("无时间码", self.cli("ask", "--all", "说明"))
        self.assertIn("01:18", self.cli("ask", "--all", "做一遍"))

    def test_explain_pause(self):
        self.demo()
        self.cli("mark", "sample-c", "unavailable")
        result = self.cli("ask", "带熟手还要每天问进度吗？")
        self.assertIn("来源失效", result)
        self.assertNotIn("平时让他自己决定", result)

    def test_partial_failure_is_atomic(self):
        self.cli("import", self.put([dict(url=U, text="原文")]))
        old = self.state()
        self.cli(
            "import",
            "--new-batch",
            self.put([dict(item_id="987654321", text="新内容"), dict(url=U, text="冲突")]),
            fail=True,
        )
        self.assertEqual(old, self.state())


if __name__ == "__main__":
    unittest.main()
