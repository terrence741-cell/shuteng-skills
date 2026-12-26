"""Exercise suggestion, consent and storage through the same public API as the CLI."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_meeting_pro import run


def add(key, text, scope="客户会", category="承诺"):
    return dict(action="ADD", id=key, category=category, scope=scope, text=text)


class RulesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / ".meeting-pro"
        self.call("init", confirmed=True, tracking=True)

    def call(self, op, **params):
        return run(self.root, dict(op=op, **params))

    def edit(self, *actions):
        return self.call("edit", revision=self.call("inspect")["revision"],
                         actions=list(actions), confirmed=True)

    def review(self, *actions):
        return self.call("review", snapshot=self.call("inspect")["snapshot"],
                         actions=list(actions))

    def window(self, n=0):
        for i in range(10):
            self.call("finish", id=str(n+i), signals=["保留交期前提"] if i < 3 else [])

    def test_suggest_and_accept(self):
        self.window()
        view = self.call("inspect")
        change = add("delivery", "写明交期的前提")
        change.update(refs=list(view["evidence"]))
        self.review(change)
        self.assertFalse(self.call("read", scope="客户会")["rules"])
        self.call("finish", id="next")
        token = self.call("inspect")["pending"]["token"]
        for wrong in [dict(token=token), dict(token="wrong", confirmed=True)]:
            with self.assertRaises(ValueError):
                self.call("accept", **wrong)
        self.call("accept", token=token, confirmed=True)
        self.assertFalse(self.call("read", scope="内会")["rules"])
        self.assertEqual(len(self.call("read", scope="客户会")["rules"]), 1)
        self.assertFalse(self.call("inspect")["pending"])
        self.assertEqual(self.call("read")["count"], 11)

    def test_feedback_coverage(self):
        for i in range(10):
            self.call("finish", id=str(i), signals=["别猜", "别补"] if i < 2 else [])
        refs = list(self.call("inspect")["evidence"])
        for bad in [refs, refs[:1], refs+["missing"], refs*2]:
            with self.assertRaises(ValueError):
                self.review(dict(add("test", "不猜"), refs=bad))
        with self.assertRaises(ValueError):
            self.review()
        self.assertTrue(self.call("read")["due"])
        self.review(dict(action="IGNORE", refs=refs))
        self.assertFalse(self.call("inspect")["pending"])

    def test_merge_and_retire(self):
        self.edit(add("a","交期保留前提"), add("b","区分要求和接受"))
        self.edit(dict(action="MERGE", id="a", sources=["b"],
                       text="区分愿望和承诺，保留前提"))
        self.assertEqual(self.call("inspect")["usage"]["count"], 1)
        self.edit(dict(action="RETIRE", id="a"))
        self.assertFalse(self.call("inspect")["rules"])

    def test_conflict_and_duplicate(self):
        self.edit(add("a","同名要核实"), add("b","同名要核实","部门会"))
        for bad in [add("d","同名 要核实。"), add("a","新规则"),
                    dict(action="MERGE", id="a", sources=["b"], text="合并"),
                    dict(action="UPDATE", id="c", text="缺失"),
                    dict(action="UPDATE", id="a", scope="*", text="扩大范围"),
                    dict(action="MERGE", id="a", sources=["a"], text="吞掉自己"),
                    add("over","文"*101)]:
            with self.assertRaises(ValueError):
                self.edit(bad)
        self.assertEqual(len(self.call("inspect")["rules"]), 2)

    def test_no_partial_updates(self):
        self.edit(add("a","甲"))
        state = self.call("inspect")
        with self.assertRaises(ValueError):
            self.edit(dict(action="RETIRE", id="a"), add("b","x"*101))
        self.assertEqual(state, self.call("inspect"))
        self.edit(dict(action="UPDATE", id="a", text="乙"))
        with self.assertRaises(ValueError):
            self.call("edit", actions=[add("c","新")], confirmed=True,
                      revision=state["revision"])

    def test_failed_commit_keeps_proposal(self):
        self.window()
        self.review(dict(add("d","改"), refs=list(self.call("inspect")["evidence"])))
        token = self.call("inspect")["pending"]["token"]
        with patch("meeting_pro.save", side_effect=OSError("full")), self.assertRaises(OSError):
            self.call("accept", token=token, confirmed=True)
        self.assertEqual(self.call("inspect")["pending"]["token"], token)
        self.edit(add("other","新"))
        with self.assertRaises(ValueError):
            self.call("accept", token=token, confirmed=True)
        self.call("dismiss", token=token)
        self.assertFalse(self.call("inspect")["pending"])

    def test_proposal_integrity(self):
        self.window()
        self.review(dict(add("d","日期"), refs=list(self.call("inspect")["evidence"])))
        path = self.root / "feedback.json"
        token = self.call("inspect")["pending"]["token"]
        path.write_text(path.read_text().replace("日期","其他"))
        with self.assertRaises(ValueError):
            self.call("accept", token=token, confirmed=True)
        self.assertFalse(self.call("read", scope="客户会")["rules"])

    def test_retry_after_failed_cleanup(self):
        import meeting_pro
        self.window()
        self.review(dict(add("d","日期"), refs=list(self.call("inspect")["evidence"])))
        token = self.call("inspect")["pending"]["token"]
        original = meeting_pro.save
        def fail_feedback(p, content):
            if p.name == "feedback.json":
                raise OSError("disk full")
            original(p, content)
        with patch("meeting_pro.save", side_effect=fail_feedback), self.assertRaises(OSError):
            self.call("accept", token=token, confirmed=True)
        self.call("accept", token=token, confirmed=True)
        self.assertEqual(self.call("read", scope="客户会")["rules"], {"d":"日期"})
        self.assertIsNone(self.call("inspect")["pending"])

    def test_original_teamory_path_and_header(self):
        old = self.root.parent / ".teamory"
        self.root.rename(old)
        self.root = old
        state = (old / "feedback.json").read_text()
        (old / "feedback.json").rename(old / "feedback.md")
        (old / "feedback.md").write_text("# Teamory feedback\n\n```json\n" + state + "```\n")
        self.assertTrue(self.call("read")["ready"])
        self.call("finish", id="first")
        self.assertEqual(self.call("read")["count"], 1)
        self.assertTrue((old / "feedback.md").read_text().startswith("# Teamory feedback"))
        self.assertFalse((old.parent / ".meeting-pro").exists())

    def test_legacy_reads(self):
        import json
        import meeting_pro
        path = self.root / "feedback.json"
        state = json.loads(path.read_text())
        state.pop("pending")
        path.rename(self.root/"feedback.md")
        meeting_pro.write_feedback(self.root/"feedback.md", state)
        (self.root/"rules.md").rename(self.root/"untouched")
        (self.root/"preferences.md").write_text(meeting_pro.HEADER + "| * | @顺序 | 决定在前 |\n")
        self.assertEqual(self.call("read")["legacy"][0][2], "决定在前")
        self.edit(add("a","未报价"))
        self.assertEqual(len(self.call("inspect")["rules"]), 1)
        self.assertFalse(path.exists())

    def test_only_new_information_counts(self):
        self.edit(add("lead", "列原话"))
        for i in range(10):
            notes = [["加部门", "列部门"], ["补部门"], ["保留原话"]]
            self.call("finish", id=str(i), signals=notes[i] if i < len(notes) else [])
        proposal = dict(action="UPDATE", id="lead", text="列原话及部门",
                        refs=["1.1","1.2","2.1"])
        with self.assertRaises(ValueError):
            self.review(proposal, dict(action="IGNORE", refs=["3.1"]))
        self.assertTrue(self.call("read")["due"])
        self.call("note", id="3", signals=["加部门"])
        proposal["refs"].append("4.1")
        self.review(proposal, dict(action="IGNORE", refs=["3.1"]))
        self.assertTrue(self.call("inspect")["pending"])

    def test_expiry_and_shutdown(self):
        for stop in (False, True):
            self.window(self.call("read")["count"])
            self.review(dict(add("s","按场次列交期"), refs=list(self.call("inspect")["evidence"])))
            token = self.call("inspect")["pending"]["token"]
            if stop:
                self.call("tracking", confirmed=True, enabled=False)
            else:
                self.window(10)
                self.assertTrue(self.review(dict(action="IGNORE",
                                                refs=list(self.call("inspect")["evidence"])))["expired"])
            with self.assertRaises(ValueError):
                self.call("accept", token=token, confirmed=True)
            self.assertEqual(self.call("inspect")["usage"]["count"], 0)

    def test_category_and_bypass(self):
        self.edit(*(add("r"+str(i), "区分"+str(i)) for i in range(8)))
        with self.assertRaises(ValueError):
            self.edit(add("overflow","多的一条"))
        with self.assertRaises(ValueError):
            self.call("set", table="preferences", key="绕过", value="内容", confirmed=True)
        self.assertEqual(len(self.call("inspect")["rules"]), 8)


if __name__ == "__main__":
    unittest.main()
