"""Offline reproducible synthetic workloads. Counts Unicode characters, not tokens."""
import json
from pathlib import Path
import tempfile
import time
from test_meeting_pro import run, HERE


def chars(obj):
    return len(json.dumps(obj, ensure_ascii=False))


def simulate(root, size, unique):
    def call(op, **kw):
        return run(root, dict(op=op, **kw))

    call("init", confirmed=True, tracking=True)
    call("set", table="profile", key="@角色", value="运营主管", confirmed=True)
    call("edit", revision=call("inspect")["revision"], confirmed=True, actions=[
        dict(action="ADD", id="first", scope="*", category="表达", text="先列明确决策")])
    log = 0
    reviews = 0
    peak = 0
    t = time.perf_counter()
    for i in range(1, size + 1):
        index = i if unique else i % 20 + 1
        key = f"器件{index:05d}"
        value = f"配件{index:05d}，限采购会议核对型号"
        call("set", table="profile", scope="采购", key=key, value=value, confirmed=True)
        log += len(f"| 采购 | {key} | {value} |\n")
        result = call("finish", id=str(i), signals=["不要把送检当验收", "简化标题"])
        peak = max(peak, len((root / "feedback.json").read_text()))
        if result["due"]:
            state = call("inspect")
            assert list(state["evidence"].values()).count("简化标题") == 10
            call("review", snapshot=state["snapshot"],
                 actions=[dict(action="IGNORE", refs=list(state["evidence"]))])
            reviews += 1
        if i in (10, 100, 1000, size):
            query = dict(scope="采购", terms=[key])
            current = call("read", **query)
            assert ["采购", key, value] in current["profile"]
            oldest = call("read", scope="采购", terms=["器件00001" if unique else "器件00002"])
            assert len(oldest["profile"]) == 2
            tables = sum(len((root/f).read_text()) for f in ["profile.md", "rules.md"])
            count = len((root/"profile.md").read_text().splitlines()) - 3
            assert count == (i if unique else min(i, 20))
            assert reviews == i // 10
            print("unique" if unique else "repeat", i, count, log, tables,
                  peak, chars(current), reviews, round(time.perf_counter() - t, 2), flush=True)
            assert chars(current) < 400
            assert peak < 2400


def dense(root):
    """Include due-review overhead and measure all pages, not just the first."""
    def call(op, **kw):
        return run(root, dict(op=op, **kw))

    call("init", confirmed=True, tracking=True)
    for i in range(60):
        call("set", table="profile", key=f"型号{i:03d}", value=f"名称{i:03d}", confirmed=True)
    call("edit", revision=call("inspect")["revision"], confirmed=True, actions=[
        dict(action="ADD", id=f"r{i}", scope="*", category="表达", text=f"核对第{i}项")
        for i in range(6)])
    for i in range(10):
        call("finish", id=str(i), signals=[f"第{j}类" + "示"*42 + str(i) for j in range(3)])
    query = dict(terms=[f"型号{i:03d}" for i in range(60)])
    sizes = []
    for cycle in ("due", "regular"):
        found = set()
        pages = total = 0
        while True:
            r = call("read", page=pages, **query)
            assert "evidence" not in r and ("rules" in r) == (pages == 0)
            pages += 1
            total += chars(r)
            found.update(row[1] for row in r["profile"])
            if not r["profile_more"]:
                break
        assert len(found) == 60
        sizes.append(total)
        print(cycle, "terms", len(found), "pages", pages, "response chars", total)
        if cycle == "due":
            state = call("inspect")
            assert len(state["evidence"]) == 30
            call("review", snapshot=state["snapshot"],
                 actions=[dict(action="IGNORE", refs=list(state["evidence"]))])
    assert sizes[0] - sizes[1] < 2000


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as box:
        dense(Path(box)/".meeting-pro")
    print("skill chars", len((HERE.parent/"SKILL.md").read_text()) if (HERE.parent/"SKILL.md").exists() else "-")
    print("workload N rows naive_append table_chars peak_feedback query_chars reviews seconds")
    for unique, size in [(False, 10000), (True, 1000)]:
        with tempfile.TemporaryDirectory() as box:
            simulate(Path(box)/".meeting-pro", size, unique)
