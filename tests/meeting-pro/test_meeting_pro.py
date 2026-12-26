"""Run from the repository root with python3 -B tests/meeting-pro/test_meeting_pro.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[2] / "skills/meeting-pro/scripts"
sys.path.insert(0, str(HERE))
from meeting_pro import run


class MeetingProTest(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name) / ".meeting-pro"

    def call(self, op, **kw):
        return run(self.root, dict(op=op, **kw))

    def discard(self):
        view = self.call("inspect")
        self.call("review", snapshot=view["snapshot"],
                  actions=[dict(action="IGNORE", refs=list(view["evidence"]))])

    def test_consent_and_read(self):
        self.assertFalse(self.call("read")["ready"])
        self.assertFalse(self.root.exists())
        with self.assertRaises(ValueError):
            self.call("init")
        self.assertFalse(self.root.exists())
        self.call("init", confirmed=True)
        with self.assertRaises(ValueError):
            self.call("finish", id="1")
        with self.assertRaises(ValueError):
            self.call("set", table="profile", key="姓名", value="甲", confirmed="false")
        self.assertEqual(self.call("read")["profile"], [])

    def test_scopes_and_explicit_edits(self):
        self.call("init", confirmed=True)
        def change(scope, value, **extra):
            return self.call("set", table="profile", scope=scope, key="王总",
                             value=value, confirmed=True, **extra)
        for i in range(30):
            change("甲组", "王芳")
        change("乙组", "王鹏")
        self.assertEqual(self.call("read", terms=["王总"])["profile"], [])
        self.assertEqual(self.call("read", scope="乙组", terms=["王总"])["profile"],
                         [["乙组", "王总", "王鹏"]])
        with self.assertRaises(ValueError):
            change("乙组", "李明")
        change("乙组", "王新", previous="王鹏")
        change("乙组", "", previous="王新")
        self.assertEqual((self.root / "profile.md").read_text().count("王总"), 1)

    def test_late_corrections(self):
        self.call("init", confirmed=True, tracking=True)
        self.call("finish", id="0001")
        for i in range(3):
            self.call("note", id="0001", signals=["验收需复核"])
        for i in range(2, 11):
            self.call("finish", id=str(i))
        self.assertEqual(list(self.call("inspect")["evidence"].values()), ["验收需复核"])
        with self.assertRaises(ValueError):
            self.call("finish", id="11")
        self.discard()
        with self.assertRaises(ValueError):
            self.call("note", id="0001")

    def test_stale_review(self):
        self.call("init", confirmed=True, tracking=True)
        for i in range(10):
            self.call("finish", id=str(i))
        first = self.call("inspect")
        self.call("note", id="9", signals=["用词有误"])
        with self.assertRaises(ValueError):
            self.call("review", actions=[], snapshot=first["snapshot"])
        self.assertEqual(list(self.call("inspect")["evidence"].values()), ["用词有误"])

    def test_aborted_init(self):
        from meeting_pro import HEADER
        self.root.mkdir()
        (self.root/"profile.md").write_text(HEADER)
        self.call("init", confirmed=True)
        with self.assertRaises(ValueError):
            self.call("init", confirmed=True, tracking=True)
        self.assertFalse(self.call("read")["tracking"])

    def test_pinned(self):
        self.call("init", confirmed=True)
        def pin(key):
            self.call("set", confirmed=True, table="profile", key=key, value="核对")
        for i in range(6):
            pin("@"+str(i))
        with self.assertRaises(ValueError):
            pin("@7")
        pin("客户")
        self.assertEqual(len(self.call("read")["profile"]), 6)

    def test_paging(self):
        self.call("init", confirmed=True)
        for i in range(25):
            self.call("set", table="profile", scope="采购", key=f"称呼{i}",
                      value="先核数字", confirmed=True)
        pages = [self.call("read", scope="采购", page=i, all=True) for i in range(3)]
        self.assertEqual([p["profile_more"] for p in pages], [True, True, False])
        self.assertEqual(len({r[1] for p in pages for r in p["profile"]}), 25)

    def test_isolation(self):
        self.call("init", confirmed=True)
        self.call("set", table="profile", key="@角色", value="运营", confirmed=True)
        other = self.root.parent/"team2"/".meeting-pro"
        other.parent.mkdir()
        run(other, dict(op="init", confirmed=True))
        self.assertEqual(run(other, dict(op="read"))["profile"], [])
        with self.assertRaises(ValueError):
            self.call("set", table="../other", key="@角色", value="销售", confirmed=True)
        with self.assertRaises(ValueError):
            self.call("set", table="profile", key="换行", value="x\ny", confirmed=True)

    def test_tracking(self):
        self.call("init", confirmed=True, tracking=True)
        for i in range(10):
            self.call("finish", id="case"+str(i), signals=["先列待办"]*2)
        self.assertTrue(self.call("finish", id="case9")["duplicate"])
        state = self.call("read")
        self.assertTrue(state["due"])
        self.assertEqual(list(self.call("inspect")["evidence"].values()), ["先列待办"]*10)
        self.assertFalse(state["rules"])
        self.assertNotIn("case9", (self.root / "feedback.json").read_text())
        with self.assertRaises(ValueError):
            self.call("review", actions=[], snapshot="wrong")
        self.discard()
        self.assertFalse(self.call("read")["due"])
        self.assertTrue(self.call("finish", id="case9")["duplicate"])
        self.call("tracking", enabled=False, confirmed=True)
        self.assertNotIn("先列待办", (self.root / "feedback.json").read_text())
        self.assertFalse(self.call("read")["tracking"])

    def test_atomic_errors(self):
        self.call("init", confirmed=True)
        file = self.root / "profile.md"
        file.write_text("用户手动编辑的其他内容")
        with self.assertRaises(ValueError):
            self.call("set", table="profile", key="名称", value="甲", confirmed=True)
        self.assertEqual(file.read_text(), "用户手动编辑的其他内容")

    def test_cross_meeting_terms(self):
        self.call("init", confirmed=True)
        self.call("set", table="profile", key="青原", value="仅对客户名称改为清源",
                  confirmed=True)
        for scope in ["内部讨论", "客户会"]:
            self.assertEqual(len(self.call("read", terms=["青原客户"], scope=scope)["profile"]), 1)
        self.assertFalse(self.call("read", terms=["其他"])["profile"])

    @unittest.skipIf(sys.platform == "win32", "POSIX file lock")
    def test_crash_releases_lock(self):
        self.call("init", confirmed=True)
        p = subprocess.run([sys.executable, "-B", "-c",
                            "import os,sys; from meeting_pro import locked; from pathlib import Path\n"
                            "with locked(Path(sys.argv[1])): os._exit(31)", str(self.root)], cwd=HERE)
        self.assertEqual(p.returncode, 31)
        self.assertTrue(self.call("read")["ready"])

    def test_cli(self):
        p = subprocess.run([sys.executable, "-B", str(HERE / "meeting_pro.py"), str(self.root)],
                           input='{"op":"read"}', text=True, capture_output=True, check=True)
        self.assertFalse(json.loads(p.stdout)["ready"])


if __name__ == "__main__":
    unittest.main()
