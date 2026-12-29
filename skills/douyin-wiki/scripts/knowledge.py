"""Evidence-backed pages and editable Markdown for the local knowledge map."""

import json
import posixpath
import re
from datetime import datetime

import wiki as w

KINDS = {
    "topic": "01-主题",
    "insight": "02-洞察",
    "person": "04-人物",
    "tool": "05-工具",
    "concept": "06-概念",
}
MAP = "00-知识地图.md"
NOTES = "\n\n<!-- personal-notes -->\n"
RULES = """# 本库维护规则

- 先收录授权原文，按实际内容归纳。没有可靠观点时保留原文，不凑数。
- 复用已有主题。区分原作者、助手归纳与个人笔记，保留适用条件、分歧和出处。
- 洞察、人物、工具、概念按需生长。修改原稿先留备份，复核受影响的归纳。
- 「我的笔记」下方由你自由编辑，不交给模型。若改了上方正文，新内容另存待合并文件。
- 网页按库内证据生成，不会读取 Markdown 手写内容。只在本机打开，分享前先移除私人资料。
"""


def identity(item):
    w.check(isinstance(item, dict) and item.get("kind") in KINDS, "请检查页面类型")
    return w.sha(item["kind"] + "|" + w.normalized(w.clean(item.get("title"), 70)))[:20]


def version(page):
    return w.sha(json.dumps(page, ensure_ascii=False, sort_keys=True))[:24]


def catalog(db, ids, history):
    w.check(ids != [] or not history, "空批次不能读取历史")
    out = []
    for key, page in db.get("pages", {}).items():
        if ids is not None and not history and not w.contained(page, ids):
            continue
        row = dict(id=key, kind=page["kind"], title=page["title"], base=version(page))
        why = w.reason(db, page)
        if why:
            row["paused"] = why
        else:
            row.update(
                summary=page["summary"],
                disagreement=page["disagreement"],
                ideas=[p["idea"] for p in page["points"]],
            )
        out.append(row)
    return out


def grow(db, path, ids, history=False):
    proposals = w.records(path)
    w.check(isinstance(proposals, list) and proposals, "请提供非空页面数组")
    pages = db.setdefault("pages", {})
    seen = set()
    allowed = set(ids) if ids is not None else None
    for item in proposals:
        key = identity(item)
        w.check(key not in seen, "同一批次有重名页面，请合并")
        seen.add(key)
        old = pages.get(key)
        w.check(
            not old or history or allowed is None or w.contained(old, allowed),
            "该页引用了批外来源，请核对既有归纳的使用范围",
        )
        points = w.checked_points(db, item.get("points"), allowed)
        # Carry verified history locally. Input cannot supply new cross-batch quotes.
        refs = {(p["source"], p["cue"]) for p in points}
        prior = []
        for p in old["points"] if old else []:
            source = db["sources"][p["source"]]
            if not source["available"] or source["revision"] != p["revision"]:
                w.check(
                    allowed is None or p["source"] in allowed, "旧证据待复核，需重新选入对应来源"
                )
                continue
            if (p["source"], p["cue"]) not in refs:
                prior.append(p)
        points = prior + points
        w.independent(db, points)
        rel = item.get("related", [])
        w.check(isinstance(rel, list) and len(rel) <= 30, "关联需为页面引用数组")
        related = set(old["related"] if old else [])
        related.update(identity(r) for r in rel)
        w.check(key not in related, "不能自链")
        page = dict(
            kind=item["kind"],
            title=old["title"] if old else w.clean(item["title"], 70),
            summary=w.clean(item.get("summary"), 2200),
            disagreement=(
                w.clean(item["disagreement"], 1000)
                if item.get("disagreement")
                else (old["disagreement"] if old and not w.reason(db, old) else "")
            ),
            points=sorted(points, key=lambda p: (p["source"], p["cue"])),
            related=sorted(related),
        )
        if old != page:
            w.check(
                item.get("base") == (version(old) if old else None),
                "页面已存在或版本已变，请重读 map 并用当前 base 更新",
            )
            pages[key] = page
    for key in seen:
        for target in pages[key]["related"]:
            other = pages.get(target)
            w.check(
                other and (history or allowed is None or w.contained(other, allowed)),
                "关联页面不存在或超出本批范围",
            )
    return len(seen)


def visible(db):
    valid = {k: p for k, p in db.get("pages", {}).items() if not w.reason(db, p)}
    links = {k: set() for k in valid}
    for key, page in valid.items():
        for other in page["related"]:
            if other in valid:
                links[key].add(other)
                links[other].add(key)
    return [dict(p, id=k, related=sorted(links[k])) for k, p in valid.items()]


def filename(group, title, key):
    name = re.sub(r"[^\w\u3400-\u9fff-]+", "-", title)[:42].strip("-_") or "资料"
    return f"{group}/{name}-{key[:10]}.md"


def link(label, target, start=MAP, fragment=""):
    rel = posixpath.relpath(target, posixpath.dirname(start) or ".")
    return "[" + w.md(label) + "](" + rel + fragment + ")"


def log_changes(db, old):
    events = []
    for k, p in db.get("pages", {}).items():
        earlier = old.get("pages", {}).get(k)
        if earlier != p:
            events.append(
                ("更新" if earlier else "新建") + KINDS[p["kind"]][3:] + " · " + p["title"]
            )
        elif bool(w.reason(db, p)) != bool(w.reason(old, earlier)):
            events.append(("暂停" if w.reason(db, p) else "恢复") + " · " + p["title"])
    for name, word in (("sources", "来源"), ("cards", "问题卡")):
        n = sum(old.get(name, {}).get(k) != s for k, s in db[name].items())
        if n:
            events.append(f"{word}新增或变更 {n} 条")
    if events:
        db.setdefault("activity", []).append(
            [datetime.now().astimezone().isoformat(timespec="seconds"), events]
        )


def documents(db):
    pages = db.get("pages", {})
    active = {p["id"]: p for p in visible(db)}
    titles = db.setdefault("raw_titles", {})
    raw = {
        k: filename("03-原文", titles.setdefault(k, s["title"]), w.sha(k))
        for k, s in db["sources"].items()
    }
    paths = {k: filename(KINDS[p["kind"]], p["title"], k) for k, p in pages.items()}
    docs = {
        "WIKI-RULES.md": RULES,
        "log.md": "# 更新记录\n\n"
        + "\n".join(
            "- " + date + "　" + w.md("、".join(events))
            for date, events in reversed(db.get("activity", []))
        )
        + "\n",
    }
    index = [
        "# 知识地图",
        "",
        "> " + ("自编演示" if db["demo"] else "本机私有资料") + " · " + w.summary(db),
        "",
        link("更新记录", "log.md")
        + " · "
        + link("维护规则", "WIKI-RULES.md")
        + " · "
        + link("离线网页", "index.html"),
    ]
    if not active:
        index += ["", "有可用原文后，由助手归纳主题。没有可靠依据的内容只留原稿。"]
    back = {k: [] for k in raw}
    for kind, folder in KINDS.items():
        group = [(k, p) for k, p in pages.items() if p["kind"] == kind]
        if not group:
            continue
        index += ["", "## " + folder[3:], ""]
        for k, page in group:
            path = paths[k]
            title = page["title"]
            why = w.reason(db, page)
            index.append(
                "- " + link(title, path) + "　" + ("待复核" if why else w.md(page["summary"]))
            )
            lines = ["# " + w.md(title), "", link("返回知识地图", MAP, path), ""]
            if why:
                lines += ["待复核 · " + why + "，暂停展示归纳。"]
            else:
                lines += [w.md(page["summary"])]
                if page["disagreement"]:
                    lines += ["", "## 分歧与适用条件", "", w.md(page["disagreement"])]
                lines += ["", "## 依据", ""]
                for point in page["points"]:
                    src = point["source"]
                    n = point["cue"]
                    s = db["sources"][src]
                    tag = w.stamp(s["cues"][n - 1]["ms"]) + f" · 第 {n} 段"
                    lines += [
                        "- "
                        + w.md(point["idea"])
                        + "　"
                        + link(s["title"] + " · " + tag, raw[src], path, "#段落-" + str(n)),
                        "  - 「" + w.md(point["quote"]) + "」",
                    ]
                    back[src].append(link(title, path, raw[src]))
                if active[k]["related"]:
                    lines += ["", "## 关联阅读", ""] + [
                        "- " + link(pages[t]["title"], paths[t], path) for t in active[k]["related"]
                    ]
            docs[path] = "\n".join(lines)
    states = w.phases(db)
    index += ["", "## 视频原文", ""]
    for k, s in db["sources"].items():
        path = raw[k]
        title = s["title"]
        index.append("- " + link(title, path) + "　" + states[k])
        lines = [
            "# " + w.md(title),
            "",
            link("返回知识地图", MAP, path) + " · " + states[k] + " · " + w.label(s),
            "",
        ]
        if s["url"]:
            lines += ["[原视频](" + s["url"] + ")", ""]
        if back[k]:
            lines += ["关联阅读　" + " · ".join(dict.fromkeys(back[k])), ""]
        if s["available"]:
            for n, c in enumerate(s["cues"], 1):
                lines += [f"### 段落-{n}", "", w.stamp(c["ms"]) + "　" + w.md(c["text"]), ""]
        docs[path] = "\n".join(lines)
    docs[MAP] = "\n".join(index)
    return docs


def plan_files(root, db, old):
    """Keep user notes, route edited generated bodies to separate proposals."""
    log_changes(db, old)
    hashes = {}
    writes = {}
    previous = old.get("documents", {})
    conflicts = {}
    expected = {}
    for name, body in documents(db).items():
        if name == MAP and conflicts:
            body += "\n\n## 手改正文已保留\n\n优先核对以下待合并版本。已暂停的旧结论请勿沿用。\n\n"
            for original, replacement in conflicts.items():
                body = body.replace("](" + original + ")", "](" + replacement + ")")
                body += "- " + link(replacement, replacement) + "\n"
        target = root / name
        parent = target.parent
        w.check(not parent.is_symlink() and not target.is_symlink(), "知识页不能指向软链接")
        parent.mkdir(mode=0o700, exist_ok=True)
        prefix = body.rstrip() + NOTES
        new = w.sha(prefix)
        suffix = "## 我的笔记\n\n"
        expected[name] = None
        if target.exists():
            current = w.read(target, 256_000_000)
            expected[name] = w.sha(current)
            head, sep, tail = current.partition(NOTES)
            actual = w.sha(head + sep)
            if sep and actual in (
                previous.get(name),
                new,
                old.get("prior_documents", {}).get(name),
            ):
                suffix = tail
            else:
                # Unknown or hand-edited. Never replace it, even if the user removed the marker.
                hashes[name] = previous.get(name)
                if new != previous.get(name):
                    alternate = target.with_name(target.stem + "-待合并-" + new[:10] + ".md")
                    w.check(not alternate.is_symlink(), "待合并文件不能为软链接")
                    rel = str(alternate.relative_to(root).as_posix())
                    conflicts[name] = rel
                    if not alternate.exists():
                        writes[rel] = prefix + suffix
                        expected[rel] = None
                continue
            if actual == new:
                hashes[name] = new
                continue
        hashes[name] = new
        writes[name] = prefix + suffix
    if conflicts:
        print(f"保留手改正文，{len(conflicts)} 个页面的新内容已另存待合并。")
    db["documents"] = hashes
    if hashes != previous:
        db["prior_documents"] = previous
    return writes, expected
