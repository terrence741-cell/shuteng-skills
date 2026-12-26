"""Optional operations must never change a user's files."""
import json
import random
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_meeting_pro import run, HERE
from test_rules import add
import meeting_pro


class ReadOnlyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/".meeting-pro"

    def request(self, op, **kw):
        return run(self.root, dict(op=op, **kw))

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.glob("*")}

    def test_missing(self):
        self.assertEqual(self.request("pages"), [{"ready": False}])
        self.assertFalse(self.root.exists())

    def test_pages_match_each_read(self):
        self.request("init", confirmed=True)
        with (self.root/"preferences.md").open("w") as f:
            f.write(meeting_pro.HEADER)
            for i in range(25):
                f.write(f"| * | sku{i:03} | 内容{i} |\n")
        for i in range(42):
            self.request("set", confirmed=True, table="profile", scope="A" if i%2 else "*",
                         key=f"SKU{i:03}", value=f"名称{i}")
        saved = self.files()
        for scope in ["A","B","*"]:
            for n in [0,1,12,13,24,25,42,60]:
                query = dict(scope=scope, terms=[f"sku{i:03}" for i in range(n)])
                expected = []
                while True:
                    p = self.request("read", page=len(expected), **query)
                    expected.append(p)
                    if not p["profile_more"] and not p["legacy_more"]:
                        break
                self.assertEqual(self.request("pages", **query), expected)
        self.assertEqual(self.files(), saved)

    def test_unicode_selection_against_original_predicate(self):
        rng = random.Random(33371)
        alphabet = "abcABC%.-+?客户组別αß™😀ﬃ\u0300İ@"

        def word():
            return "".join(rng.choices(alphabet, k=rng.randint(1, 6)))

        for _ in range(5000):
            rows = {(rng.choice(["*", "内", "外"]), word()): "值" for _ in range(30)}
            terms = [word() for _ in range(rng.randrange(20))]
            scope = rng.choice(["内", "外", "*"])
            page = rng.choice([0, 0, 1])
            words = [t.casefold() for t in terms]
            expected = [[s, k, v] for (s, k), v in rows.items() if s in ("*", scope)
                        and (k.startswith("@") or any(k.casefold() in w for w in words))]
            expected.sort(key=lambda r: (r[0] != scope, r[1].startswith("@"), r[1]))
            start = page * 12
            self.assertEqual(meeting_pro.select(rows, dict(terms=terms, page=page, scope=scope)),
                             (expected[start:start+12], len(expected) > start+12))

    def test_exact_casefold_and_term_boundaries(self):
        self.request("init", confirmed=True)
        for key in ["xy", "a.*", "ß", "世界", "例", "@常驻"]:
            self.request("set", confirmed=True, table="profile", key=key, value="条目")
        q = dict(terms=["x","y","a123","ABCSS","SS","世","界","例子"])
        self.assertEqual([r[1] for r in self.request("read", **q)["profile"]],
                         ["ß","例","@常驻"])
        with self.assertRaises(ValueError):
            self.request("pages", page=1)
        with self.assertRaises(ValueError):
            self.request("pages", terms=["a"]*61)

    def make_plan(self):
        self.request("init", tracking=True, confirmed=True)
        self.request("edit", confirmed=True, revision=self.request("inspect")["revision"],
                     actions=[add("a","分清承诺"),add("b","写明前提")])
        for i in range(10):
            self.request("finish",id=str(i),signals=["写前提","补依据"])
        edits = [dict(action="MERGE",id="a",sources=["b"],text="分清承诺并写明前提"),
                 add("d","列出依据")]
        actions = [dict(action, refs=[f"{i}.{j}" for i in range(1,11)])
                   for j,action in enumerate(edits,1)]
        proposal = self.request("review",snapshot=self.request("inspect")["snapshot"],
                                actions=actions)["pending"]
        return proposal

    def test_prepare_is_readonly_and_indivisible(self):
        plan = self.make_plan()
        saved = self.files()
        for ids in [[], ["b"], ["a","a"], ["d","absent"], "a"]:
            with self.assertRaises(ValueError):
                self.request("prepare", token=plan["token"], ids=ids)
        with self.assertRaises(ValueError):
            self.request("prepare", token="stale", ids=["a"])
        edit = self.request("prepare", token=plan["token"], ids=["a"])
        self.assertEqual(edit, dict(op="edit", revision=plan["revision"],
                                    actions=plan["changes"][:1]))
        with self.assertRaises(ValueError):
            run(self.root, edit)
        self.assertEqual(self.files(),saved)
        run(self.root,dict(edit, confirmed=True))
        self.assertEqual(self.request("inspect")["rules"]["a"]["text"], "分清承诺并写明前提")
        self.assertEqual(len(self.request("inspect")["rules"]), 1)
        with self.assertRaises(ValueError):
            self.request("prepare", token=plan["token"], ids=["d"])

    def test_prepare_rechecks_budget(self):
        self.request("init", tracking=True, confirmed=True)
        self.request("edit", revision=self.request("inspect")["revision"],confirmed=True,
                     actions=[add(f"r{i}",f"内容{i}") for i in range(8)])
        for i in range(10):
            self.request("finish", id=str(i), signals=["替换","取消"])
        plan = self.request("review",snapshot=self.request("inspect")["snapshot"],
            actions=[dict(add("other","新规则"),refs=[f"{i}.1" for i in range(1,11)]),
                     dict(action="RETIRE",id="r0",refs=[f"{i}.2" for i in range(1,11)])])["pending"]
        saved = self.files()
        with self.assertRaises(ValueError):
            self.request("prepare",token=plan["token"],ids=["other"])
        self.assertEqual(saved,self.files())

    def test_locate_timestamp_boundaries(self):
        rows = ["100:05", "00:05:20", "01:00:05.24", "10:01:00:05", "01:00:05.241",
                "00:01:00.001:00:05", "[00:05]", "会议 00:05,300"]
        query = dict(lines=rows, anchors=["00:05", "01:00:05", "01:00:05.24"])
        self.assertEqual(meeting_pro.locate(query), [[7, 8], [3, 5], [3]])

    def test_locate_only_returns_positions(self):
        payload = {"lines":["甲 00:02:19.500", "同意试用", "乙 00:02:19", "同意试用", "100:02:17"],
                   "anchors":["00:02:19","同意试用","00:02:17","同意上线","00:02:19.500"]}
        proc = subprocess.run([sys.executable,"-B",str(HERE/"meeting_pro.py"),"--locate"],
                              input=json.dumps(payload),text=True,capture_output=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(json.loads(proc.stdout), [[1,3],[2,4],[],[],[1]])
        self.assertFalse(self.root.exists())


if __name__ == "__main__":
    unittest.main()
