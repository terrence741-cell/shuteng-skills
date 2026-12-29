"""Local, offline evidence store for an explicitly selected set of Douyin videos."""

import argparse, hashlib, html, json, os, re, sys, tempfile, unicodedata
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    sys.modules["wiki"] = sys.modules[__name__]
import knowledge

SKILL = Path(__file__).resolve().parents[1]
SAMPLE = SKILL / "assets" / "sample"
BOOK = "观点库.md"
OUTPUTS = ("wiki.json", BOOK, "index.html")
VERSION = "douyin-wiki/1"


class Problem(ValueError):
    pass


def check(ok, message):
    if not ok:
        raise Problem(message)


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def clean(text, limit=1000):
    check(isinstance(text, str), "需要文本字段")
    text = " ".join(text.split())
    check(
        text and len(text) <= limit and all(c.isprintable() for c in text),
        "文字为空、过长或含控制字符",
    )
    return text


def read(path, limit=8_000_000):
    check(not path.is_symlink() and path.is_file(), "找不到普通文件，或传入了软链接")
    check(path.stat().st_size <= limit, "文件太大，请分批处理")
    return path.read_text(encoding="utf-8-sig")


def normalized(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s).casefold())


def stamp(ms):
    if ms is None:
        return "无时间码"
    minutes, seconds = divmod(ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return (
        (f"{hours:02}:" if hours else "")
        + f"{minutes:02}:{seconds:02}"
        + (f".{ms%1000:03}" if ms % 1000 else "")
    )


def millis(s):
    m = re.fullmatch(r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})(?:[,.](\d{1,3}))?", s)
    check(m and int(m[2]) < 60 and int(m[3]) < 60, "时间码应为 [时:]分:秒，分秒小于 60")
    return (3600 * int(m[1] or 0) + 60 * int(m[2]) + int(m[3])) * 1000 + int(
        (m[4] or "").ljust(3, "0")
    )


def cues(text, ext):
    out = []

    last_time = -1

    def add(start, body):
        nonlocal last_time
        if start is not None:
            check(start >= last_time, "时间码倒序，请核对字幕")
            last_time = start
        out.append({"ms": start, "text": clean(body, 8000)})

    if ext in (".vtt", ".srt"):
        for block in re.split(r"\n[ \t]*\n+", text.strip()):
            lines = block.strip().splitlines()
            if not lines or lines[0].startswith(("WEBVTT", "NOTE ", "STYLE", "REGION")):
                continue
            if "-->" not in lines[0]:
                lines = lines[1:]
            check(len(lines) >= 2 and "-->" in lines[0], "字幕块缺少时间范围或正文")
            first, last = lines[0].split("-->", 1)
            check(last.strip(), "字幕缺少结束时间")
            start = millis(first.strip())
            check(millis(last.strip().split()[0]) > start, "结束时间必须晚于起点")
            add(start, html.unescape(re.sub(r"<[^>]*>", "", " ".join(lines[1:]))))
    else:
        for line in text.splitlines():
            if not line.strip():
                continue
            m = re.match(r"^\s*\[([\d:.,]+)\]\s*(.*)", line)
            if not m:
                m = re.match(r"^\s*((?:\d{1,3}:)?\d{1,2}:\d\d(?:[.,]\d{1,3})?)\s+(.+)", line)
            if m:
                add(millis(m[1]), m[2])
            else:
                check(not re.match(r"^\s*\[\d+:", line), "时间码格式错误")
                add(None, line)
    check(out, "没有读到有效字幕")
    return out


def source_key(row, demo):
    if demo:
        check(row.get("id") in ("sample-a", "sample-b", "sample-c"), "样例编号有误")
        return row["id"], ""
    item = row.get("item_id", row.get("aweme_id"))
    if item is not None:
        check(
            type(item) in (str, int) and re.fullmatch(r"[0-9]{5,24}", str(item)),
            "作品 ID 不合法，请保留原始数字字符串",
        )
        item = str(item)
    url = row.get("url", row.get("share_url"))
    if url is None and item:
        url = "https://www.douyin.com/video/" + item
    check(
        isinstance(url, str) and url and not re.search(r"[\s\\\x00-\x1f]", url),
        "请提供抖音作品链接或作品 ID",
    )
    parsed = urlsplit(url)
    host = parsed.netloc.lower()
    check(parsed.scheme == "https", "仅接受 HTTPS 作品链接")
    if host == "v.douyin.com":
        match = re.fullmatch(r"/([a-zA-Z0-9_-]{2,80})/?", parsed.path)
        check(match and not item, "短链须单独导入，无法离线验证与作品 ID 的对应")
        return "short-" + match[1], "https://v.douyin.com/" + match[1] + "/"
    hit = re.fullmatch(r"/video/([0-9]{5,24})/?", parsed.path)
    check(
        host in {"www.douyin.com", "douyin.com"} and hit,
        "仅接受抖音视频页或分享短链，主页和图文暂不支持",
    )
    check(not item or item == hit[1], "作品 ID 与链接不符")
    return hit[1], "https://www.douyin.com/video/" + hit[1]


def records(path):
    data = read(path)
    if path.suffix.lower() == ".txt":
        lines = [x.strip() for x in data.splitlines() if x.strip()]
        out = []
        for n, line in enumerate(lines, 1):
            hits = re.findall(r'https://[^\s，。！？、<>“”"]+', line)
            check(len(hits) == 1, f"第 {n} 行需要且只允许一个分享网址")
            out.append(dict(url=hits[0]))
        return out
    check(path.suffix.lower() in (".json", ".jsonl"), "清单须为 TXT、JSON 或 JSONL")
    return (
        json.loads(data)
        if path.suffix.lower() == ".json"
        else [json.loads(l) for l in data.splitlines() if l.strip()]
    )


def ingest(db, path, replace=False, demo=False, pick=None, allowed=None):
    batch = records(path)
    check(isinstance(batch, list) and batch, "请只保留自己选中的条目，使用非空数组")
    if pick:
        check(
            all(re.fullmatch(r"[0-9]{5,24}|short-[a-zA-Z0-9_-]{2,80}", s) for s in pick),
            "只选作品 ID 或 short-短码",
        )
        selected = []
        located = set()
        for row in batch:
            if not isinstance(row, dict):
                continue
            try:
                key, _ = source_key(row, False)
            except ValueError:
                continue
            if key in pick:
                selected.append(row)
                located.add(key)
        check(set(pick) == located, "有选定的 ID 未找到或与网址不符，未导入")
        batch = selected
    seen = {}
    selected_ids = {}
    stats = dict(新增=0, 补充=0, 未变=0)
    for i, row in enumerate(batch, 1):
        try:
            check(isinstance(row, dict), "每项须为对象")
            key, url = source_key(row, demo)
            check(allowed is None or key in allowed, "补录来源超出指定批次")
            selected_ids[key] = None
            prev = db["sources"].get(key)
            check(
                not {k.lower() for k in row}.intersection(
                    {
                        "cookie",
                        "access_token",
                        "authorization",
                        "token",
                        "headers",
                        "password",
                        "secret",
                    }
                ),
                "请去掉认证字段，仅导入干净清单",
            )
            subs = prev["cues"] if prev else []
            fields = [k for k in ("file", "text", "high_quality_text") if row.get(k) is not None]
            check(len(fields) <= 1, "file、text、high_quality_text 三选一")
            if fields:
                if fields[0] == "file":
                    name = row["file"]
                    check(
                        type(name) == str
                        and "/" not in name
                        and "\\" not in name
                        and not name.startswith("."),
                        "只选清单同目录的字幕文件名",
                    )
                    f = path.parent / name
                    check(
                        f.suffix.lower() in (".srt", ".vtt", ".txt"),
                        "仅支持 SRT、VTT、TXT，音视频请先转写",
                    )
                    subs = cues(read(f), f.suffix.lower())
                else:
                    subs = cues(row[fields[0]], ".txt")
            tags = row.get("tags", prev["tags"] if prev else [])
            check(isinstance(tags, list) and len(tags) <= 16, "tags 应为最多 16 个短标签的列表")
            tags = list(dict.fromkeys(clean(x, 30) for x in tags))
            if not tags and subs:
                corpus = " ".join(v["text"] for v in subs)
                for tag, pattern in (
                    ("管理", "授权|验收|派活|汇报|分工"),
                    ("沟通", "复述|反馈|沟通"),
                    ("业务", "客户|采购|报价|交期"),
                ):
                    if re.search(pattern, corpus):
                        tags.append(tag)
                if not tags:
                    tags.append("待分类")
            title = clean(row.get("title", prev["title"] if prev else "收藏 " + key), 150)
            fp = sha(json.dumps(subs, ensure_ascii=False, sort_keys=True))
            obj = dict(
                title=title,
                url=url,
                tags=tags,
                cues=subs,
                revision=fp,
                available=prev["available"] if prev else True,
            )
            if prev and prev["revision"] == fp and prev.get("text_origin") == "mlx-whisper":
                obj["text_origin"] = "mlx-whisper"
            if prev and not fields and "tags" not in row:
                obj["tags"] = prev["tags"]
            if key in seen and fields and seen[key] and fp != seen[key]:
                raise Problem("同一清单含两份不同字幕，请分开核对")
            if fields:
                seen[key] = fp
            if prev and prev["cues"] and prev["revision"] != fp:
                check(replace, "字幕已变化，请确认后使用 --replace 更新，原观点须复核")
            name = "新增" if not prev else "未变" if obj == prev else "补充"
            stats[name] += 1
            db["sources"][key] = obj
        except (ValueError, OSError, TypeError) as exc:
            raise Problem(
                f"第 {i} 项："
                + (str(exc) if isinstance(exc, Problem) else "无法读取，请检查文件、编码或字段格式")
            ) from None
    return stats, list(selected_ids)


def batch_id(db, ids):
    # Same selection and evidence can be replayed without mutating the library.
    versions = [(k, db["sources"][k]["revision"]) for k in ids]
    return sha(json.dumps([db["library_id"], db.get("account"), versions], sort_keys=True))[:32]


def register(db, ids):
    import secrets

    check(ids, "空批次不能登记")
    if "library_id" not in db:
        db["library_id"] = secrets.token_hex(16)
    token = batch_id(db, ids)
    db.setdefault("batches", {})[token] = ids
    return token


def receipt(token, ids, **details):
    print(json.dumps({"batch": token, "ids": ids, **details}))


def selection(db, token):
    if token is None:
        return None
    if token == "empty":
        return []
    ids = db.get("batches", {}).get(token)
    check(ids and batch_id(db, ids) == token, "批次无效或原文已变，请核对库和本次导入结果")
    return ids


def contained(card, keys):
    return all(p["source"] in keys for p in card["points"])


def scoped(db, ids):
    if ids is None:
        return db
    sources = {k: db["sources"][k] for k in ids}
    cards = {k: c for k, c in db["cards"].items() if contained(c, sources)}
    # Keep the actual state of selected sources, even if a supporting card is
    # hidden because it also cites a different batch. Never render this subset.
    stages = phases(db)
    pages = {k: p for k, p in db.get("pages", {}).items() if contained(p, sources)}
    return dict(sources=sources, cards=cards, pages=pages, stages={k: stages[k] for k in ids})


def words_hash(video):
    return sha(normalized("".join(c["text"] for c in video["cues"])))


def duplicates(db):
    seen = {}
    for key, s in db["sources"].items():
        if s["cues"] and s["available"]:
            seen.setdefault(words_hash(s), []).append(key)
    return [group for group in seen.values() if len(group) > 1]


def checked_points(db, points, allowed):
    result = []
    check(isinstance(points, list) and 0 < len(points) <= 20, "每张卡需 1–20 个有出处的观点")
    for p in points:
        check(isinstance(p, dict), "观点需注明证据")
        src = p.get("source")
        check(allowed is None or src in allowed, "观点来源超出指定批次")
        video = db["sources"].get(src)
        check(video and video["available"], "来源不存在或标记失效")
        quote = clean(p.get("quote"), 240)
        matches = [n for n, x in enumerate(video["cues"], 1) if quote in x["text"]]
        if "cue" in p:
            check(type(p["cue"]) == int, "cue 应为从 1 起的整数")
            matches = [n for n in matches if n == p["cue"]]
        check(len(matches) == 1, "原话找不到或匹配多段，请核对 source、quote、cue")
        n = matches[0]
        point = dict(
            source=src,
            cue=n,
            quote=quote,
            idea=clean(p.get("idea"), 280),
            revision=video["revision"],
        )
        check(
            not any((y["source"], y["cue"]) == (src, n) for y in result),
            "同一证据段重复，请合并观点",
        )
        result.append(point)
    independent(db, result)
    return result


def independent(db, result):
    ids = {p["source"] for p in result}
    check(
        len({words_hash(db["sources"][k]) for k in ids}) == len(ids),
        "两条来源字幕同文，不能当作独立证据",
    )


def compose(db, path, replace=False, allowed=None):
    items = records(path)
    check(isinstance(items, list) and items, "请提供非空的观点数组")
    for obj in items:
        check(isinstance(obj, dict), "每张观点卡须为对象")
        question = clean(obj.get("question"), 120)
        key = sha(normalized(question))[:16]
        old = db["cards"].get(key)
        if allowed is not None:
            check(not old or contained(old, allowed), "同题旧卡引用了批次外来源，请先核对授权")
        aliases = obj.get("aliases", [])
        check(isinstance(aliases, list) and len(aliases) <= 12, "aliases 为短语数组")
        card = dict(
            question=question,
            answer=clean(obj.get("answer")),
            action=clean(obj["action"]) if obj.get("action") else "",
            aliases=[clean(x, 50) for x in aliases],
            points=[],
        )
        card["points"] = checked_points(db, obj.get("points"), allowed)
        check(not old or old == card or replace, "同问题已有不同结论，核对后使用 --replace")
        db["cards"][key] = card


def reason(db, card):
    for p in card["points"]:
        s = db["sources"][p["source"]]
        if not s["available"]:
            return "来源失效"
        if s["revision"] != p["revision"]:
            return "字幕变更"
    return ""


def label(s):
    if not s["available"]:
        return "已标记失效"
    if not s["cues"]:
        return "待补字幕"
    if s.get("text_origin") == "mlx-whisper":
        return "本地机器稿 · 可回查"
    return "含无时间码段落" if any(c["ms"] is None for c in s["cues"]) else "可回查"


def phases(db):
    if "stages" in db:
        return db["stages"]
    used = set()
    invalid = set()
    for card in [*db["cards"].values(), *db.get("pages", {}).values()]:
        dest = invalid if reason(db, card) else used
        dest.update(p["source"] for p in card["points"])
    return {
        k: (
            "来源失效"
            if not s["available"]
            else (
                "待补文字"
                if not s["cues"]
                else "已入库" if k in used else "待复核" if k in invalid else "待提炼"
            )
        )
        for k, s in db["sources"].items()
    }


def stage(db, key):
    return phases(db)[key]


def summary(db):
    from collections import Counter

    counts = Counter(phases(db).values())
    stale = sum(bool(reason(db, c)) for c in db["cards"].values())
    total = len(db.get("pages", {}))
    paused = sum(bool(reason(db, p)) for p in db.get("pages", {}).values())
    return f"来源 {len(db['sources'])} · 已入库 {counts['已入库']} · 待补文字 {counts['待补文字']} · 待提炼 {counts['待提炼']} · 待复核来源 {counts['待复核']} · 来源失效 {counts['来源失效']} · 可用卡 {len(db['cards'])-stale} · 待复核卡 {stale} · 知识页 {total-paused} · 待复核页 {paused}"


def cite(s, n):
    return f"{s['title']} · {stamp(s['cues'][n-1]['ms'])} · 第 {n} 段 " + s["url"]


def score(q, s):
    q = normalized(q)
    s = normalized(s)
    if q in s:
        return 1000 + len(q)
    if len(q) <= 3:
        return 0
    if s and s in q and len(s) > 1:
        return 500 + len(s)
    units = {q[i : i + 2] for i in range(len(q) - 1) if q[i : i + 2].isalnum()}
    units -= set("如何 怎么 什么 一个 才能 可以 视频 收藏 问题 时候 有没有 哪些".split())
    return sum(x in s for x in units)


def ask(db, q):
    q = clean(q, 160)
    found = []
    paused = []
    for card in db["cards"].values():
        rank = max(score(q, x) for x in [card["question"], *card["aliases"]])
        why = reason(db, card)
        if rank and why:
            paused.append((card["question"], why))
        elif rank:
            found.append((rank, card))
    for p in db.get("pages", {}).values():
        why = reason(db, p)
        rank = score(q, p["title"])
        if why:
            if rank:
                paused.append((p["title"], why))
            continue
        rank = max(rank, score(q, p["summary"]), score(q, p["disagreement"]))
        if rank:
            found.append(
                (
                    rank,
                    dict(
                        question=p["title"],
                        answer=p["summary"],
                        action="",
                        points=p["points"],
                        disagreement=p["disagreement"],
                    ),
                )
            )
    for title, why in paused[:3]:
        print("待复核 · " + why + "，暂停展示建议：" + title)
    if found:
        for _, c in sorted(found, key=lambda x: -x[0])[:3]:
            print("\n" + c["question"] + "\n综合建议　" + c["answer"])
            if c.get("disagreement"):
                print("分歧与适用条件　" + c["disagreement"])
            if c["action"]:
                print("可以试试　" + c["action"])
            for p in c["points"]:
                print(
                    "•",
                    p["idea"],
                    "\n ",
                    cite(db["sources"][p["source"]], p["cue"]),
                    "\n  「" + p["quote"] + "」",
                )
    hits = []
    for key, s in db["sources"].items():
        if not s["available"]:
            continue
        for n, x in enumerate(s["cues"], 1):
            rank = score(q, x["text"])
            if rank:
                hits.append((rank, key, n, x["text"]))
    if hits:
        print("\n相关原文（按字面匹配）")
        for _, k, n, t in sorted(hits, key=lambda x: -x[0])[:5]:
            print(cite(db["sources"][k], n), t[:230])
    if not found and not hits and not paused:
        print("没有匹配的可用证据。可换一个具体关键词，或补充有来源的字幕。")


def md(s):
    return re.sub(r"([\\\[\]<>*_#^|!~$" + chr(96) + r"])", r"\\\1", s)


def render(db):
    listing = [
        "# 收藏有用",
        "> " + ("虚构演示，字幕片段均为自编。" if db["demo"] else "个人资料，仅在本机使用。"),
        summary(db),
        "",
    ]
    active = []
    related = {}
    for code, card in db["cards"].items():
        if not reason(db, card):
            for key in dict.fromkeys(p["source"] for p in card["points"]):
                related.setdefault(key, []).append(code)
    for code, card in db["cards"].items():
        why = reason(db, card)
        listing.extend(["## " + md(card["question"]), ""])
        if why:
            listing.append(f"待复核 · {why}。已暂停展示建议。\n")
            continue
        active.append(card)
        listing.append("**综合建议**　" + md(card["answer"]) + " ^q-" + code + "\n")
        if card["action"]:
            listing.append("**可以试试**　" + md(card["action"]) + "\n")
        for p in card["points"]:
            s = db["sources"][p["source"]]
            listing.extend(
                [
                    "- " + md(p["idea"]),
                    "  - " + md(cite(s, p["cue"])),
                    "  - 原话「" + md(p["quote"]) + "」",
                ]
            )
        neighbours = list(
            dict.fromkeys(
                other
                for p in card["points"]
                for other in related.get(p["source"], [])
                if other != code
            )
        )
        if neighbours:
            listing.append("\n同一来源还回答了这些问题")
            for other in neighbours[:5]:
                q = md(db["cards"][other]["question"])
                listing.append(f"- [[#^q-{other}|{q}]]")
        listing.append("")
    listing.extend(["## 资料目录", ""])
    catalog = {}
    stages = phases(db)
    for k, s in db["sources"].items():
        listing.append(
            "- "
            + md(f"{s['title']} · {stages[k]} · {label(s)} · {'、'.join(s['tags'])} " + s["url"])
        )
        catalog[k] = dict(
            title=s["title"],
            url=s["url"],
            tags=s["tags"],
            status=stages[k] + " · " + label(s),
            cues=(
                [dict(at=stamp(x["ms"]), text=x["text"]) for x in s["cues"]]
                if s["available"]
                else []
            ),
        )
    pages = knowledge.visible(db)
    payload = json.dumps(
        dict(
            demo=db["demo"],
            cards=active,
            sources=catalog,
            pages=pages,
            pausedPages=len(db.get("pages", {})) - len(pages),
            stale=len(db["cards"]) - len(active),
        ),
        ensure_ascii=False,
    )
    template = read(SKILL / "assets" / "view.html")
    check(template.count("__WIKI_DATA__") == 1, "页面模板损坏，请重新安装")
    page = template.replace(
        "__WIKI_DATA__",
        payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"),
    )
    return {BOOK: "\n".join(listing) + "\n", "index.html": page}


def load(root):
    check(not root.is_symlink(), "请选择独立的实际目录")
    dbpath = root / "wiki.json"
    if not root.exists() or (root.is_dir() and not any(root.iterdir())):
        return dict(format=VERSION, demo=False, sources={}, cards={})
    check(root.is_dir() and dbpath.is_file(), "请选一个新目录，避免覆盖其他资料")
    db = json.loads(read(dbpath, 128_000_000))
    check(isinstance(db, dict) and db.get("format") == VERSION, "不是兼容的观点库")
    for k, s in db["sources"].items():
        if db["demo"]:
            check(k in {"sample-a", "sample-b", "sample-c"} and not s["url"], "演示来源无效")
        else:
            check(source_key(s, False) == (k, s["url"]), "来源标识与链接不匹配")
        check(
            s["revision"] == sha(json.dumps(s["cues"], ensure_ascii=False, sort_keys=True)),
            "字幕校验失败，勿直接改数据库",
        )
    return db


def save(root, db, old, force=False):
    # wiki.json is replaced before the generated views. On interruption a
    # view may still be the exact version on disk before this transaction.
    previous = {}
    keep_book = False
    for name in OUTPUTS[1:]:
        p = root / name
        check(not p.is_symlink(), "输出不能是软链接")
        if p.exists():
            previous[name] = sha(read(p, 256_000_000))
            if (
                name == BOOK
                and not db["demo"]
                and name in old.get("views", {})
                and previous[name]
                not in (old["views"][name], old.get("previous_views", {}).get(name))
            ):
                keep_book = True
                previous[name] = old["views"][name]
                print("保留手改的观点库.md，请从知识地图查看最新内容。")
                continue
            check(
                previous[name]
                in (old.get("views", {}).get(name), old.get("previous_views", {}).get(name)),
                "生成页有手工改动，请先移走该页再运行",
            )
    documents, expected = knowledge.plan_files(root, db, old)
    if not force and db == old and previous == old.get("views") and not documents:
        return
    views = render(db)
    db["previous_views"] = previous
    db["views"] = {k: sha(v) for k, v in views.items()}
    if keep_book:
        views.pop(BOOK)
    raw = json.dumps(db, ensure_ascii=False, indent=2) + "\n"
    check(len(raw.encode()) <= 128_000_000, "超过本版单库容量，请另起一库")
    files = {"wiki.json": raw, **views, **documents}
    temp = []
    try:
        for k, v in files.items():
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf8", newline="\n", dir=root, delete=False
            ) as w:
                temp.append((Path(w.name), root / k))
                w.write(v)
                w.flush()
                os.fsync(w.fileno())
        for t, p in temp:
            key = p.relative_to(root).as_posix()
            if key in expected or key in OUTPUTS[1:]:
                check(
                    not p.parent.is_symlink() and not p.is_symlink(), "生成目录已变，请核对后重试"
                )
                current = sha(read(p, 256_000_000)) if p.exists() else None
                check(
                    current == expected.get(key, previous.get(key)),
                    "写入期间笔记发生变更，已保留手改内容，请重试",
                )
            os.replace(t, p)
    finally:
        for t, p in temp:
            if t.exists():
                t.unlink()


def main():
    parser = argparse.ArgumentParser(description="收藏有用 · 离线导入、编写观点卡和回查原话")
    parser.add_argument("--wiki", required=True, type=Path, help="独立资料目录，不要用仓库根目录")
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("import", "compose"):
        cmd = sub.add_parser(name)
        cmd.add_argument("input", type=Path)
        if name == "import":
            cmd.add_argument("--pick", action="append", help="只处理指定作品 ID，可重复使用")
        cmd.add_argument("--replace", action="store_true", help="明确同意替换对应字幕或同题卡片")
    for op in ("map", "grow"):
        cmd = sub.add_parser(
            op, help="读取归纳目录" if op == "map" else "校验并合并助手生成的知识页"
        )
        if op == "grow":
            cmd.add_argument("input", type=Path)
        cmd.add_argument(
            "--history", action="store_true", help="允许本批复用库内已有归纳，不能读取旧批次的全文"
        )
    sub.add_parser("demo")
    sub.add_parser("status")
    sub.add_parser("render")
    sub.add_parser("topics", help="列出已有问题、出处和复核状态，避免重复建卡")
    queue = sub.add_parser("queue", help="只列待提炼和待复核的素材与旧卡，不自动调用模型")
    queue.add_argument(
        "--evidence", action="store_true", help="输出授权材料的编号、时间和原话，供本次整理"
    )
    queue.add_argument("--limit", type=int, choices=range(1, 101), default=5)
    queue.add_argument(
        "--for-map",
        action="store_true",
        help="列出尚未归入有效知识页的原稿，包括仅有旧问题卡的来源",
    )
    query = sub.add_parser("ask")
    query.add_argument("question")
    source = sub.add_parser("source")
    source.add_argument("key")
    mark = sub.add_parser("mark")
    mark.add_argument("key")
    mark.add_argument("state", choices=["active", "unavailable"])
    for name in (
        "map",
        "grow",
        "import",
        "compose",
        "mark",
        "status",
        "ask",
        "source",
        "queue",
        "topics",
    ):
        cmd = sub.choices[name]
        cmd.allow_abbrev = False
        scope = cmd.add_mutually_exclusive_group()
        scope.add_argument(
            "--batch", action="append", help="仅处理本次导入返回的批次，补录也使用此参数"
        )
        if name == "import":
            scope.add_argument(
                "--new-batch", action="store_true", help="按本次明确选中的清单另开批次"
            )
        else:
            scope.add_argument("--all", action="store_true", help="已明确获准处理整个库")
    a = parser.parse_args()
    root = a.wiki.expanduser().absolute()
    check(
        SKILL not in root.resolve().parents and root.resolve() != SKILL, "请把个人库放在技能目录外"
    )

    def resolve_scope(db):
        if a.mode in ("demo", "render"):
            return None
        if a.batch is not None:
            check(len(a.batch) == 1, "一次只允许指定一个批次")
            return selection(db, a.batch[0])
        if a.mode == "import":
            check(
                not db["sources"] or a.new_batch, "已有库补录请用 --batch，另选材料请用 --new-batch"
            )
        else:
            check(db["demo"] or a.all, "请指定 --batch 批次编号，明确授权全库时才用 --all")
        return None

    if a.mode in ("map", "status", "ask", "source", "queue", "topics"):
        db = load(root)
        ids = resolve_scope(db)
        check(ids == [] or (root / "wiki.json").is_file(), "尚未建库，先运行 import 或 demo")
        if a.mode == "map":
            print(json.dumps(knowledge.catalog(db, ids, a.history), ensure_ascii=False))
            return
        if a.mode == "queue" and a.for_map:
            mapped = {p["source"] for page in knowledge.visible(db) for p in page["points"]}
        db = scoped(db, ids)
        if a.mode == "topics":
            for card in db["cards"].values():
                print(
                    reason(db, card) or "可用",
                    card["question"],
                    ", ".join(dict.fromkeys(p["source"] for p in card["points"])),
                )
            return
        if a.mode == "ask":
            return ask(db, a.question)
        if a.mode in ("status", "queue"):
            print(summary(db))
            stages = phases(db)
            count = 0
            for k, s in db["sources"].items():
                if a.mode == "queue":
                    if a.for_map:
                        if k in mapped or not s["available"] or not s["cues"]:
                            continue
                    elif stages[k] not in ("待复核", "待提炼"):
                        continue
                if a.mode == "queue" and count >= a.limit:
                    print("后面还有待处理来源，请分批整理。")
                    break
                print(k, stages[k], label(s), s["title"], "、".join(s["tags"]))
                if a.mode == "queue" and a.evidence:
                    for i, line in enumerate(s["cues"], 1):
                        print(i, stamp(line["ms"]), line["text"])
                count += 1
            for group in duplicates(db):
                print("同文待核", " / ".join(group))
            for card in db["cards"].values():
                if reason(db, card):
                    print("待复核", card["question"], reason(db, card))
            for page in db.get("pages", {}).values():
                if reason(db, page):
                    print("待复核", page["title"], reason(db, page))
        else:
            check(a.key in db["sources"], "不存在此来源")
            s = db["sources"][a.key]
            print(s["title"], label(s), s["url"])
            for i, x in enumerate(s["cues"], 1):
                print(i, stamp(x["ms"]), x["text"])
        return
    import copy

    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not root.is_symlink(), "拒绝软链接目录")
    lock = root / ".wiki-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise Problem("库被占用，请确认其他导入已结束后重试")
    try:
        db = load_with_lock(root)
        ids = resolve_scope(db)
        check(ids != [], "空批次不能写入")
        old = copy.deepcopy(db)
        if a.mode == "demo":
            check(db["demo"] or (not db["sources"] and not db.get("account")), "演示请使用空目录")
            db["demo"] = True
            stats, _ = ingest(db, SAMPLE / "selected.json", demo=True)
            compose(db, SAMPLE / "cards.json")
            knowledge.grow(db, SAMPLE / "pages.json", None)
        elif a.mode == "import":
            check(not db["demo"], "个人材料请另选目录")
            stats, imported = ingest(
                db, a.input, a.replace, pick=a.pick, allowed=set(ids) if ids is not None else None
            )
            if ids is None:
                ids = imported
            token = register(db, ids)
        else:
            check(db["sources"], "请先导入来源")
            if a.mode == "grow":
                knowledge.grow(db, a.input, ids, a.history)
            if a.mode == "compose":
                compose(db, a.input, a.replace, allowed=set(ids) if ids is not None else None)
            if a.mode == "mark":
                check(ids is None or a.key in ids, "来源超出指定批次")
                check(a.key in db["sources"], "不存在此来源")
                db["sources"][a.key]["available"] = a.state == "active"
        save(root, db, old, force=a.mode == "render")
        if a.mode in ("import", "demo"):
            print(" · ".join(f"{k} {v}" for k, v in stats.items()))
        if a.mode == "grow":
            newkeys = set(db["pages"]) - set(old.get("pages", {}))
            changed = sum(
                page != old.get("pages", {}).get(key) for key, page in db["pages"].items()
            )
            print(f"知识页新增 {len(newkeys)} · 更新 {changed-len(newkeys)}")
        view = scoped(db, ids)
        print(summary(view))
        if duplicates(view):
            print("有同文来源，运行 status 核对，勿重复计为证据。")
        if ids is None:
            print("可打开", root / "index.html")
        if a.mode == "import":
            receipt(token, ids, imported=imported)
    finally:
        lock.rmdir()


def load_with_lock(root):
    if not any(p.name != ".wiki-lock" for p in root.iterdir()):
        return dict(format=VERSION, demo=False, sources={}, cards={})
    return load(root)


if __name__ == "__main__":
    try:
        main()
    except Problem as e:
        sys.exit("未完成：" + str(e))
    except json.JSONDecodeError as e:
        sys.exit(f"JSON 格式错误，请检查第 {e.lineno} 行")
    except (KeyError, TypeError, ValueError, UnicodeError, AttributeError, IndexError):
        sys.exit("输入结构或编码错误，请核对示例并保存为 UTF-8")
    except OSError as e:
        sys.exit(f"文件读写失败（{e.errno}），请检查路径、权限和磁盘空间")
