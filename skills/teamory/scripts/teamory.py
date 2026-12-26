"""Optional local Markdown store. One private .teamory directory per team."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

TABLES = ("profile", "preferences")
HEADER = "| 范围 | 键 | 内容 |\n| --- | --- | --- |\n"
MARK = "# Teamory feedback\n\n```json\n"
PAGE = 12
WINDOW = 10


def require(condition, message):
    if not condition:
        raise ValueError(message)


def field(value, limit=60):
    require(isinstance(value, str) and 0 < len(value) <= limit and
            value == value.strip() and value.isprintable() and "|" not in value,
            "字段须为单行非空短文本，不含竖线或首尾空格")
    return value


def read_file(path):
    require(not path.is_symlink(), "拒绝跟随资料软链接")
    return path.read_text(encoding="utf-8")


def save(path, content):
    require(not path.is_symlink(), "拒绝覆盖软链接")
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                     delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def load_table(path):
    text = read_file(path)
    require(text.startswith(HEADER), "请检查资料表头，停止写入")
    rows = {}
    for line in text[len(HEADER):].splitlines():
        require(line.startswith("| ") and line.endswith(" |"), "资料行格式异常")
        scope, key, value = line[2:-2].split(" | ")
        pair = (field(scope), field(key))
        require(pair not in rows, "发现重复键，请先核对")
        if pair not in rows and pair[1].startswith("@"):
            pinned = sum(s == pair[0] and k.startswith("@") for s, k in rows)
            require(pinned < 6, "当前范围常驻项已满，请改用相关关键词或核实后合并")
        rows[pair] = field(value, 160)
    return rows


def change(root, req):
    table = req["table"]
    require(table in TABLES, "未知资料表")
    path = root / (table + ".md")
    rows = load_table(path)
    pair = (field(req.get("scope", "*")), field(req["key"]))
    value = req["value"]
    if rows.get(pair) == value and value is not None:
        return {"changed": False}
    require(rows.get(pair) == req.get("previous"), "原值有变化，核实后再改")
    if value == "":
        require(pair in rows, "无此记录")
        del rows[pair]
    else:
        if pair not in rows and pair[1].startswith("@"):
            pinned = sum(s == pair[0] and k.startswith("@") for s, k in rows)
            require(pinned < 6, "当前范围常驻项已满，请改用相关关键词或核实后合并")
        rows[pair] = field(value, 160)
    save(path, HEADER + "".join(f"| {s} | {k} | {v} |\n"
                                for (s, k), v in rows.items()))
    return {"changed": True}


def select(rows, req):
    scope = field(req.get("scope", "*"))
    terms = req.get("terms", [])
    require(isinstance(terms, list) and len(terms) <= 60, "最多传 60 个关键词")
    words = [field(t).casefold() for t in terms]
    page = req.get("page", 0)
    require(type(page) is int and page >= 0, "页码从 0 开始")
    hits = []
    for (s, k), v in rows.items():
        if s not in ("*", scope):
            continue
        if req.get("all") is True or k.startswith("@") or any(k.casefold() in w for w in words):
            hits.append([s, k, v])
    hits.sort(key=lambda row: (row[0] != scope, row[1].startswith("@"), row[1]))
    start = page * PAGE
    return hits[start:start+PAGE], len(hits) > start+PAGE


def initial(enabled):
    require(type(enabled) is bool, "开关须为布尔值")
    return dict(tracking=enabled, count=0, reviewed=0, recent=[], signals={})


def write_feedback(path, state):
    save(path, MARK + json.dumps(state, ensure_ascii=False, indent=2) + "\n```\n")


def feedback(path):
    raw = read_file(path)
    require(raw.startswith(MARK) and raw.endswith("\n```\n"), "反馈文件格式异常")
    state = json.loads(raw[len(MARK):-5])
    require(isinstance(state, dict) and set(state) == set(initial(False)) and
            type(state["tracking"]) is bool and type(state["count"]) is int and
            type(state["reviewed"]) is int and 0 <= state["reviewed"] <= state["count"]
            and state["count"] - state["reviewed"] <= WINDOW
            and isinstance(state["signals"], dict) and isinstance(state["recent"], list),
            "反馈状态异常")
    return state


def operate(root, req):
    op = req["op"]
    path = root / "feedback.md"
    if op == "init":
        # A crash before the final state file may leave empty table headers.
        for p in root.iterdir():
            if p.name == ".guard" and os.name == "nt":
                continue
            require(p.name in ("profile.md", "preferences.md") and read_file(p) == HEADER,
                    "已有资料或未知文件，不能重复初始化")
        state = initial(req.get("tracking", False))
        for table in TABLES:
            save(root / (table + ".md"), HEADER)
        write_feedback(path, state)
        return {"ready": True}
    state = feedback(path)
    due = state["count"] - state["reviewed"] == WINDOW
    snapshot = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:16]
    if op == "read":
        result = dict(ready=True, tracking=state["tracking"], count=state["count"], due=due)
        if due and req.get("page", 0) == 0:
            result["snapshot"] = snapshot
            result["signals"] = dict(Counter(s for group in state["signals"].values() for s in group))
        for table in TABLES:
            result[table], result[table+"_more"] = select(load_table(root / (table+".md")), req)
        return result
    if op == "set":
        return change(root, req)
    if op == "tracking":
        enabled = req["enabled"]
        require(type(enabled) is bool, "开关须为布尔值")
        if enabled != state["tracking"]:
            write_feedback(path, initial(enabled))
        return {"tracking": enabled}
    require(state["tracking"], "未启用反馈积累")
    if op in ("finish", "note"):
        token = hashlib.sha256(field(req["id"], 120).encode()).hexdigest()[:24]
        if op == "finish":
            if token in state["recent"]:
                return {"duplicate": True, "due": due}
            require(not due, "先完成上一窗口复盘")
            state["recent"] = (state["recent"] + [token])[-2*WINDOW:]
            state["count"] += 1
        else:
            pending = state["count"] - state["reviewed"]
            require(pending and token in state["recent"][-pending:], "只能补充当前复盘周期的会议")
        signals = req.get("signals", [])
        require(isinstance(signals, list) and len(signals) <= 3, "每场最多三条摘要")
        notes = set(state["signals"].get(token, []))
        notes.update(field(item, 48) for item in signals)
        require(len(notes) <= 3, "每场最多三条摘要")
        if notes:
            state["signals"][token] = sorted(notes)
    elif op == "review":
        require(due and state["count"] == req["count"], "复盘窗口不匹配")
        require(snapshot == req.get("snapshot"), "反馈有变化，请重新读取后复盘")
        state.update(reviewed=state["count"], signals={})
    else:
        raise ValueError("未知操作")
    write_feedback(path, state)
    return dict(count=state["count"], due=state["count"]-state["reviewed"] == WINDOW)


@contextmanager
def locked(root):
    # The OS releases either lock when the process exits, even after a crash.
    if os.name == "nt":
        import msvcrt
        guard = root / ".guard"
        require(not guard.is_symlink(), "锁文件不能是软链接")
        with guard.open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            yield
    else:
        import fcntl
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)


def run(root, req):
    require(root.is_absolute() and root.name == ".teamory" and not root.is_symlink()
            and ".." not in root.parts, "请提供独立的绝对路径，以 .teamory 结尾")
    require(isinstance(req, dict) and "op" in req, "需要操作名")
    op = req["op"]
    if op in ("init", "set", "tracking"):
        require(req.get("confirmed") is True, "需要用户明确同意")
    if op == "read" and not root.exists():
        return {"ready": False}
    if op == "init":
        root.mkdir(mode=0o700, exist_ok=True)
    with locked(root):
        return operate(root, req)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "用法 teamory.py /绝对路径/.teamory，标准输入为 JSON")
        print(json.dumps(run(Path(sys.argv[1]), json.load(sys.stdin)), ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        sys.exit(f"Teamory 未完成操作，请核对资料、锁与参数：{exc}")
