"""Reproducible control runs, optionally replay an independent host's JSON plans."""
import json
from pathlib import Path
import sys
import tempfile

from phrases import cases
from test_rules import add
from test_meeting_pro import run
import rulebook


class Store:
    def __init__(self, box):
        self.root = Path(box)/".meeting-pro"
        self.call("init", confirmed=True, tracking=True)

    def call(self, op, **kw):
        return run(self.root, dict(op=op, **kw))

    def edit(self, *edits):
        return self.call("edit", actions=list(edits), confirmed=True,
                         revision=self.call("inspect")["revision"])

    def blocked(self, *edits):
        before = self.call("inspect")
        try:
            self.edit(*edits)
        except ValueError:
            assert self.call("inspect") == before
            return
        raise AssertionError("invalid edit accepted")


def repeat(db, plans=None):
    peak = 0
    kinds = {}
    refs = [f"{n}.1" for n in range(1, 11)]
    for n, batch in enumerate(cases(), 1):
        for j, phrase in enumerate(batch):
            db.call("finish", id=f"m{n}-{j}", signals=[phrase])
        view = db.call("inspect")
        assert list(view["evidence"].values()) == batch
        if plans is not None:
            actions = plans[str(n)]
        elif n == 1:
            actions = [dict(add("delivery", "客户期望的交期单列，若我方承诺要保留原有前提。"), refs=refs)]
        else:
            actions = [dict(action="IGNORE", refs=refs)]
        for a in actions:
            kinds[a["action"]] = kinds.get(a["action"], 0)+1
        result = db.call("review", snapshot=view["snapshot"], actions=actions)
        assert view["rules"] == db.call("inspect")["rules"]
        if result["pending"]:
            db.call("accept", token=result["pending"]["token"], confirmed=True)
        peak = max(peak, db.call("inspect")["usage"]["count"])
    assert peak <= 1
    assert db.call("read")["count"] == 1000
    print("1000 phrasings", kinds, "peak rules", peak, db.call("inspect")["rules"])


def reversals(db):
    db.edit(add("lead", "先列结论", category="表达"))
    for i in range(100):
        text = ["先列行动", "先列结论"][i % 2]
        db.edit(dict(action="UPDATE", id="lead", text=text))
        assert db.call("read", scope="客户会")["rules"] == {"lead": text}
    print("100 reversals, final count", db.call("inspect")["usage"]["count"])


def conflicts(db):
    # Two clients propose incompatible edits against the same prior snapshot.
    db.edit(add("lead","先说交期"))
    for i in range(50):
        revision = db.call("inspect")["revision"]
        approved = ["交期在前", "预算在前"][i % 2]
        db.edit(dict(action="UPDATE", id="lead", text=approved))
        try:
            db.call("edit", revision=revision, confirmed=True,
                    actions=[dict(action="UPDATE", id="lead", text="暂时不写交期")])
        except ValueError:
            assert db.call("read", scope="客户会")["rules"]["lead"] == approved
        else:
            raise AssertionError("stale edit succeeded")
    print("50 conflicting snapshot writes rejected")


def capacity(db):
    for i in range(40):
        db.edit(add(f"r{i}", str(i).zfill(2)+"规"*73, scope=f"场景{i%4}",
                    category=rulebook.CATEGORIES[i%6]))
    assert db.call("inspect")["usage"]["chars"] == 3000
    assert len(db.call("read", scope="场景0")["rules"]) == 10
    db.blocked(dict(action="UPDATE", id="r0", text="文"*76))
    db.edit(dict(action="UPDATE", id="r0", text="短规则"))
    db.blocked(add("extra","多一项"))
    print("3001 chars / 41st rejected, scoped read 10 of 40")


def merge(db):
    db.edit(add("date","客户想要的日期单列，保留实际承诺的条件。"))
    for i in range(100):
        db.edit(add("more","有承诺时保留原话中的先决条件。"))
        db.edit(dict(action="MERGE", id="date", sources=["more"],
                     text="客户意向日期单列。我方明确承诺时保留原话中的生效条件。"))
        assert db.call("read", scope="客户会")["rules"] == {
            "date":"客户意向日期单列。我方明确承诺时保留原话中的生效条件。"}
    print("100 merge cycles preserved approved text and scope")


if __name__ == "__main__":
    plans = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else None
    for test in [repeat, reversals, conflicts, capacity, merge]:
        with tempfile.TemporaryDirectory() as box:
            store = Store(box)
            if test is repeat:
                test(store, plans)
            else:
                test(store)
