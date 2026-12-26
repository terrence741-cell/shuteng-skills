"""Optional local Markdown store. One private .meeting-pro directory per team."""
import rulebook as rb
from contextlib import contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile

TABLES = ("profile",)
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
    counts = {}
    for line in text[len(HEADER):].splitlines():
        require(line.startswith("| ") and line.endswith(" |"), "资料行格式异常")
        scope, key, value = line[2:-2].split(" | ")
        pair = (field(scope), field(key))
        require(pair not in rows, "发现重复键，请先核对")
        if key.startswith("@"):
            counts[scope] = counts.get(scope, 0) + 1
            require(counts[scope] <= 6, "当前范围常驻项已满，请改用相关关键词或核实后合并")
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


def matches(rows, req):
    scope = field(req.get("scope", "*"))
    terms = req.get("terms", [])
    require(isinstance(terms, list) and len(terms) <= 60, "最多传 60 个关键词")
    # field rejects control characters, so no match can cross a term boundary.
    words = "\0".join(dict.fromkeys(field(t).casefold() for t in terms))
    page = req.get("page", 0)
    require(type(page) is int and page >= 0, "页码从 0 开始")
    hits = []
    for (s, k), v in rows.items():
        if s not in ("*", scope):
            continue
        if req.get("all") is True or k.startswith("@") or k.casefold() in words:
            hits.append([s, k, v])
    hits.sort(key=lambda row: (row[0] != scope, row[1].startswith("@"), row[1]))
    return hits


def page_of(hits, page):
    start = page * PAGE
    return hits[start:start+PAGE], len(hits) > start+PAGE


def select(rows, req):
    return page_of(matches(rows, req), req.get("page", 0))


def read_context(root, req, state, due, rows):
    """One consistent read. The original protocol still returns just one page."""
    first = req.get("page", 0)
    complete = req["op"] == "pages"
    if complete:
        require(first == 0, "整批读取须从首页开始")
    groups = {"profile": matches(load_table(root / "profile.md"), req)}
    old = root / "preferences.md"
    if old.exists():
        groups["legacy"] = matches(load_table(old), req)
    pages = []
    page = first
    while True:
        result = dict(ready=True, tracking=state["tracking"], count=state["count"], due=due)
        if page == 0:
            result["rules"] = {k: v["text"] for k, v in rows.items()
                               if v["scope"] in ("*", req.get("scope", "*"))}
        for key, hits in groups.items():
            result[key], result[key+"_more"] = page_of(hits, page)
        if not complete:
            return result
        pages.append(result)
        if not any(result[k+"_more"] for k in groups):
            return pages
        page += 1


def initial(enabled):
    require(type(enabled) is bool, "开关须为布尔值")
    return dict(tracking=enabled, count=0, reviewed=0, recent=[], signals={}, pending=None)


def write_feedback(path, state):
    payload = json.dumps(state, ensure_ascii=False, indent=2)
    if path.suffix == ".md":  # Maintain existing local feedback stores in place.
        payload = MARK + payload + "\n```"
    save(path, payload + "\n")


def feedback(path):
    raw = read_file(path)
    if path.suffix == ".md":
        require(raw.startswith(MARK) and raw.endswith("\n```\n"), "反馈文件格式异常")
        raw = raw[len(MARK):-5]
    state = json.loads(raw)
    state.setdefault("pending", None)
    require(isinstance(state, dict) and set(state) == set(initial(False)) and
            type(state["tracking"]) is bool and type(state["count"]) is int and
            type(state["reviewed"]) is int and 0 <= state["reviewed"] <= state["count"]
            and state["count"] - state["reviewed"] <= WINDOW
            and isinstance(state["signals"], dict) and isinstance(state["recent"], list),
            "反馈状态异常")
    require(len(state["recent"]) == min(state["count"], 2*WINDOW)
            and len(set(state["recent"])) == len(state["recent"]), "会议编号异常")
    n = state["count"] - state["reviewed"]
    for token, group in state["signals"].items():
        require(n and token in state["recent"][-n:] and isinstance(group, list)
                and len(group) <= 3, "反馈超出当前范围")
        for note in group:
            field(note, 48)
    return state


def operate(root, req):
    op = req["op"]
    path = root / "feedback.json"
    legacy = root / "feedback.md"
    if legacy.exists():
        require(not path.exists(), "两份反馈文件同时存在，请先核实版本")
        path = legacy
    book = root / "rules.md"
    if op == "init":
        empty = {"profile.md": HEADER, "rules.md": rb.HEADER}
        for p in root.iterdir():
            if p.name == ".guard" and os.name == "nt":
                continue
            require(p.name in empty and read_file(p) == empty[p.name],
                    "已有资料或未知文件，不能重复初始化")
        state = initial(req.get("tracking", False))
        for name, content in empty.items():
            save(root / name, content)
        write_feedback(path, state)
        return {"ready": True}
    state = feedback(path)
    due = state["count"] - state["reviewed"] == WINDOW
    if op == "set":
        return change(root, req)
    if op in ("read", "pages", "inspect", "review", "edit", "accept", "prepare"):
        rows = rb.decode(read_file(book)) if path != legacy or book.exists() else {}
        if op in ("read", "pages"):
            return read_context(root, req, state, due, rows)
        revision = rb.digest(rows)
        if op in ("inspect", "review"):
            snapshot = rb.digest([revision, state]) if due else None
    if op == "inspect":
        return dict(rules=rows, revision=revision, usage=rb.usage(rows), limits=rb.LIMITS,
                    snapshot=snapshot, evidence=rb.evidence(state) if due else {},
                    pending=state["pending"])
    if op == "edit":
        require(req.get("revision") == revision, "规则已变，请重新核实")
        after = rb.apply(rows, req["actions"])
        save(book, rb.encode(after))
        return {"usage": rb.usage(after)}
    if op in ("accept", "dismiss", "prepare"):
        pending = state["pending"]
        require(pending and req.get("token") == pending["token"], "建议失效，请重新核实")
        if op in ("accept", "prepare"):
            require(rb.digest({k: v for k, v in pending.items() if k != "token"}) == req["token"],
                    "建议内容已变化，请重新核实")
            if op == "prepare":
                # Proposal membership is decided by the user. Never split a MERGE
                # or copy over a consent flag. The existing edit path owns writes.
                require(revision == pending["revision"], "规则已有变化，请重新核实")
                ids = req.get("ids")
                require(isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids)
                        and len(ids) == len(set(ids)), "需明确列出不重复的目标 ID")
                selected = [c for c in pending["changes"] if c["id"] in ids]
                require(len(selected) == len(ids), "部分 ID 不属于当前建议")
                rb.apply(rows, selected)
                return dict(op="edit", revision=revision, actions=selected)
            if revision != pending["target"]:
                require(revision == pending["revision"], "规则已有变化，请重新核实")
                after = rb.apply(rows, pending["changes"])
                require(rb.digest(after) == pending["target"], "规则结果与预览不符")
                save(book, rb.encode(after))
        state["pending"] = None
        try:
            write_feedback(path, state)
        except OSError as error:
            if op == "accept":
                raise OSError("规则已保存，建议未清理。以同一 token 重试即可") from error
            raise
        return {"accepted": op == "accept"}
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
        notes = state["signals"].get(token, []).copy()
        for item in signals:
            if field(item, 48) not in notes:
                notes.append(item)
        require(len(notes) <= 3, "每场最多三条摘要")
        if notes:
            state["signals"][token] = notes
    elif op == "review":
        require(due and snapshot == req.get("snapshot"), "复盘过期，请重新读取")
        pending = rb.proposal(state, rows, req.get("actions"))
        expired = state["pending"] is not None
        state.update(reviewed=state["count"], signals={}, pending=pending)
        write_feedback(path, state)
        return {"due": False, "pending": pending, "expired": expired}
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
    require(root.is_absolute() and root.name in (".meeting-pro", ".teamory") and not root.is_symlink()
            and ".." not in root.parts, "请提供独立的绝对路径，以 .meeting-pro 或旧版 .teamory 结尾")
    require(isinstance(req, dict) and "op" in req, "需要操作名")
    op = req["op"]
    if op in ("init", "set", "tracking", "edit", "accept"):
        require(req.get("confirmed") is True, "需要用户明确同意")
    if op in ("read", "pages") and not root.exists():
        return [{"ready": False}] if op == "pages" else {"ready": False}
    if op == "init":
        root.mkdir(mode=0o700, exist_ok=True)
    with locked(root):
        return operate(root, req)


def locate(request):
    """Find literal anchors in one supplied transcript. No interpretation or I/O."""
    lines, anchors = request["lines"], request["anchors"]
    require(isinstance(lines, list) and all(isinstance(s, str) for s in lines)
            and isinstance(anchors, list) and all(isinstance(a, str) and a.strip()
                                                for a in anchors), "需要文本行和非空引用列表")
    results = []
    for anchor in anchors:
        if re.fullmatch(r"\d{1,3}:\d\d(?::\d\d)?(?:[.,]\d+)?", anchor):
            # A seconds-only timestamp can reference the same second with ms.
            # Do not match a fragment inside a longer timecode.
            pattern = re.compile(r"(?<!\d)(?<!\d[:.,])" + re.escape(anchor) + r"(?!\d|:\d)")
            hits = [i for i, line in enumerate(lines, 1) if pattern.search(line)]
        else:
            hits = [i for i, line in enumerate(lines, 1) if anchor in line]
        results.append(hits)
    return results


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "用法 meeting_pro.py /绝对路径/.meeting-pro，标准输入为 JSON")
        req = json.load(sys.stdin)
        result = locate(req) if sys.argv[1] == "--locate" else run(Path(sys.argv[1]), req)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        sys.exit(f"会有下文（Meeting Pro）未完成操作，请核对资料、锁与参数：{exc}")
