"""Deterministic checks for model-proposed edits. No network or model calls."""
from collections import Counter
import hashlib
import json
import re
import unicodedata

CATEGORIES = ("人物", "业务", "数字", "承诺", "完整性", "表达")
LIMITS = {"per_rule": 100, "per_category": 8, "count": 40, "chars": 3000}
HEADER = "| ID | 类别 | 范围 | 规则 |\n| --- | --- | --- | --- |\n"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()[:24]


def clean(value, limit):
    require(isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()
            and value.strip() == value and "|" not in value, f"字段应为 1–{limit} 字单行文本，不含竖线")
    return value


def normalized(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold()).rstrip("。.！!")


def usage(rows):
    return {"count": len(rows), "chars": sum(len(r["text"]) for r in rows.values()),
            "categories": dict(Counter(r["category"] for r in rows.values()))}


def check(rows):
    seen = set()
    for key, row in rows.items():
        require(isinstance(key, str) and re.fullmatch("[a-z][a-z0-9_-]{0,31}", key),
                "规则 ID 用小写字母起头，最长 32 位")
        require(row["category"] in CATEGORIES, "未知类别")
        scope = clean(row["scope"], 28)
        text = normalized(clean(row["text"], LIMITS["per_rule"]))
        require(text and (scope, text) not in seen, "同范围已有相同规则，优先复用")
        seen.add((scope, text))
    size = usage(rows)
    for cat, n in size["categories"].items():
        require(n <= LIMITS["per_category"], f"{cat}超过 8 条，请先核实可合并项")
    require(size["count"] <= LIMITS["count"] and size["chars"] <= LIMITS["chars"],
            "超过 40 条或正文 3000 字，请合并或精简，不自动淘汰")


def decode(raw):
    require(raw.startswith(HEADER), "规则表头异常")
    result = {}
    for line in raw[len(HEADER):].splitlines():
        require(line.startswith("| ") and line.endswith(" |"), "规则行格式异常")
        key, category, scope, text = line[2:-2].split(" | ")
        require(key not in result, "规则 ID 重复")
        result[key] = dict(category=category, scope=scope, text=text)
    check(result)
    return result


def encode(rows):
    check(rows)
    return HEADER + "".join(
        f"| {key} | {r['category']} | {r['scope']} | {r['text']} |\n"
        for key, r in sorted(rows.items()))


FIELDS = {"ADD": {"id", "category", "scope", "text"}, "UPDATE": {"id", "text"},
          "MERGE": {"id", "sources", "text"}, "RETIRE": {"id"}}


def apply(rows, changes):
    """Validate a whole batch before returning any changed data."""
    require(isinstance(changes, list) and 1 <= len(changes) <= 80, "缺少有效变更")
    after = rows.copy()
    touched = set()
    for change in changes:
        require(isinstance(change, dict), "操作格式异常")
        kind = change.get("action")
        require(kind in FIELDS and set(change) == FIELDS[kind] | {"action"}, "操作或参数不匹配")
        key = change["id"]
        sources = change.get("sources", [])
        require(isinstance(sources, list) and (kind != "MERGE" or sources), "合并需指定来源")
        for item in [key, *sources]:
            require(item not in touched, "同一批次不得重复处理一个 ID")
            touched.add(item)
            require((item in rows) == (kind != "ADD"), "目标规则不存在或 ID 已占用")
        if kind == "RETIRE":
            del after[key]
        elif kind == "ADD":
            after[key] = {f: change[f] for f in ("category", "scope", "text")}
        else:
            for src in sources:
                require(all(rows[src][k] == rows[key][k] for k in ("category","scope")),
                        "禁止跨类别、跨范围合并")
                del after[src]
            after[key] = dict(rows[key], text=change["text"])
    check(after)
    require(after != rows, "规则无变化，请用 IGNORE")
    return after


def evidence(state):
    """Window-local references. Count meetings, not variants within a meeting."""
    return {f"{i}.{j}": note
            for i, token in enumerate(state["recent"][-10:], 1)
            for j, note in enumerate(state["signals"].get(token, []), 1)}


def proposal(state, rows, actions):
    notes = evidence(state)
    require(isinstance(actions, list), "需提供复盘操作数组")
    remaining = set(notes)
    changes = []
    for item in actions:
        require(isinstance(item, dict), "复盘项格式错误")
        action = item.copy()
        refs = action.pop("refs", None)
        require(isinstance(refs, list) and refs, "缺少反馈编号")
        for ref in refs:
            require(ref in remaining, "反馈编号重复或不存在")
            remaining.remove(ref)
        if action == {"action": "IGNORE"}:
            continue
        require(len({r.split(".")[0] for r in refs}) >= 3, "不足三场独立反馈")
        changes.append(action)
    require(not remaining, "仍有未处理反馈，请明确归类或 IGNORE")
    if not changes:
        return None
    after = apply(rows, changes)
    data = dict(revision=digest(rows), changes=changes, count=state["count"],
                before=usage(rows), after=usage(after), target=digest(after))
    return dict(data, token=digest(data))
