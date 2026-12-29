"""One bounded Douyin batch. Real accounts and metered ASR require separate opt-ins."""

import argparse, copy, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wiki
from wiki import check, Problem


def window(day, tz=None):
    d = date.fromisoformat(day)
    return tuple(
        int(datetime.combine(t, datetime.min.time(), tzinfo=tz).timestamp()) * 1_000_000
        for t in (d, d + timedelta(days=1))
    )


def bind(db, permission=False):
    status = command("auth", "status")
    data = status.get("data") or {}
    check(status.get("ok") is True and data.get("open_id"), "无法核实 CLI 账号，请先自行确认登录")
    check(
        "user.video.engagement.records" not in (data.get("missing_scopes") or []),
        "缺少收藏授权，请先核对范围",
    )
    check(
        data.get("logged_in") is True or data.get("credential_status") == "expired",
        "请先核对 CLI 账号状态",
    )
    import secrets

    pin = db.get("account")
    check(pin or permission, "首次接入请核对当前账号，再显式添加 --bind-account")
    salt = pin["salt"] if pin else secrets.token_hex(16)
    tag = wiki.sha(salt + "|" + data["open_id"])
    check(not pin or pin["fingerprint"] == tag, "登录账号已变，请核对或另建独立库")
    db["account"] = {"salt": salt, "fingerprint": tag}


def persist(path, payload):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf8", delete=False) as f:
        json.dump(payload, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def cached(root, key):
    claims = root / "speech-attempts"
    check(not claims.is_symlink(), "转写记录目录异常")
    receipt = claims / (key + ".json")
    if not receipt.exists():
        return None
    data = json.loads(wiki.read(receipt, 64000000))
    if data.get("state") == "qa_pass":
        check(data["item_id"] == key and wiki.sha(data["text"]) == data["digest"], "转写缓存需核对")
        return data["text"]
    return ""


def command(*args):
    exe = shutil.which("douyin-open-cli")
    check(exe, "未找到 douyin-open-cli，请按官方指引安装；也可离线导入")
    r = subprocess.run([exe, *args], capture_output=True, timeout=90)
    try:
        result = json.loads(r.stdout or r.stderr)
    except (ValueError, UnicodeError):
        raise Problem("CLI 未返回可用 JSON，请单独检查登录与网络") from None
    check(isinstance(result, dict), "CLI 返回格式有变，未导入")
    if r.returncode and result.get("ok"):
        raise Problem("CLI 退出异常，请核实，未重试")
    return result


def unpack(obj):
    check(isinstance(obj, dict), "需要官方 CLI 收藏响应对象")
    if "ok" in obj:
        check(obj["ok"] is True, "请求未成功，请检查账号授权和网络，未重试")
        obj = obj["data"]
    check(obj.get("err_no") == 0, "收藏接口未成功，请检查账号授权、范围或服务状态")
    d = obj["data"]
    check(
        isinstance(d.get("ItemIds"), list) and isinstance(d.get("Items", []), list),
        "收藏数据格式有变，未读取",
    )
    return d


def batch(d, count):
    ids = list(dict.fromkeys(str(i) for i in d["ItemIds"][:count]))
    check(all(re.fullmatch("[0-9]{10,24}", i) for i in ids), "作品编号异常，未导入")
    rows = {i: {"item_id": i} for i in ids}
    for x in d.get("Items", []):
        item = x.get("ItemInfo") or {}
        base = item.get("BaseInfo") or {}
        key = str(base.get("Id", ""))
        if key not in rows:
            continue
        title = base.get("ItemTitle")
        if isinstance(title, str) and title.strip():
            title = " ".join(title.split())[:140]
            if not re.search(r"(?i)https?://|token=|cookie|password|[\x00-\x1f]", title):
                rows[key]["title"] = title
        for field in ("high_quality_text", "HighQualityText"):
            txt = base.get(field) or item.get(field)
            if isinstance(txt, str) and txt.strip():
                rows[key]["text"] = txt
    return list(rows.values())


def platform_text(key):
    obj = command("video", "text", "--video-id", key)
    r = obj.get("data") or {}
    if r.get("err_no") == 28001007:
        return "", "仅本人作品"
    if not obj.get("ok") or r.get("err_no") != 0:
        return "", "文字接口不可用"
    t = (r.get("data") or {}).get("high_quality_text")
    return (t, "官方文字") if isinstance(t, str) and t.strip() else ("", "无可靠文字")


def speech_json(path, label, limit):
    try:
        return json.loads(wiki.read(path, limit))
    except (OSError, ValueError, RecursionError):
        raise Problem(label + "文件缺失或格式异常") from None


def speech_manifest(root, key):
    m = speech_json(root / "manifest.json", "作品元数据", 8_000_000)
    try:
        videos = m.get("videos")
        check(
            m.get("schema_version") == "douyin-collection.v1"
            and isinstance(videos, list)
            and len(videos) == 1
            and not m.get("collection_error"),
            "作品元数据不完整",
        )
        entry = videos[0]
        check(str(entry["aweme_id"]) == key, "作品元数据编号不符")
        subtitles = entry.get("has_subtitle_metadata")
        check(subtitles is not True, "检测到字幕，先核实已有字幕")
        check(subtitles is False, "字幕状态未知，先核实已有字幕")
        return entry["duration_ms"] / 1000
    except (TypeError, KeyError, AttributeError, OverflowError):
        raise Problem("作品元数据格式异常") from None


def audio_seconds(audio):
    check(audio.is_file() and not audio.is_symlink(), "缺少音频")
    try:
        return float(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "csv=p=0",
                    str(audio),
                ],
                stderr=subprocess.DEVNULL,
                timeout=20,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Problem("音频时长检测失败") from None


def asr_text(data, audio, duration):
    check(data["schema_version"] == "cloud-asr.v1", "转写 QA 格式不符")
    # Only the companion's fixed error prefix is safe to report. Never echo the response body.
    for chunk in data["chunks"]:
        if chunk.get("status") == "failed":
            code = re.match(r"ASR HTTP ([45][0-9]{2}):", str(chunk.get("error", "")))
            if code:
                raise Problem("云转写切片失败，HTTP " + code[1])
    status = data["qa"]["status"]
    if status in ("warn", "fail"):
        raise Problem("转写 QA " + status + "，需复核")
    check(status == "pass", "转写 QA 状态未知")
    source = data["source"]
    check(source["sha256"] == hashlib.sha256(audio.read_bytes()).hexdigest(), "音频版本不符")
    check(duration > 0 and abs(source["duration"] - duration) < 2, "音频时长不符")
    check(
        source.get("requested_start", 0) == 0
        and abs(source.get("requested_end", duration) - duration) < 2,
        "仅转写部分音频",
    )
    check(data["chunks"] and all(i["status"] == "succeeded" for i in data["chunks"]), "转写不完整")
    lines = []
    prev = 0
    for seg in data["segments"]:
        a, b = seg["start"], seg["end"]
        check(0 <= prev <= a < b <= duration + 1, "转写时间异常")
        prev = a
        lines.append("[" + wiki.stamp(round(a * 1000)) + "] " + wiki.clean(seg["text"], 8000))
    check(lines and data["text"].strip(), "转写没有有效内容")
    return "\n".join(lines)


def run_tool(argv, label, timeout, *, transcript=None):
    try:
        r = subprocess.run(
            list(map(str, argv)),
            capture_output=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise Problem(label + "超时，不自动重试，请核对用量") from None
    except OSError:
        raise Problem(label + "工具启动失败") from None
    # cloud-asr also returns nonzero for QA failures. Inspect but never accept that output.
    if not r.returncode or (transcript is not None and transcript.is_file()):
        return r.returncode
    # The companion emits one event per line, including browser status before failure.
    for line in (r.stdout or b"").splitlines():
        try:
            event = json.loads(line)
        except (ValueError, TypeError, RecursionError):
            continue
        if isinstance(event, dict) and event.get("error") == "HTTPError":
            raise Problem(label + "失败，HTTPError，工具未提供状态码")
    raise Problem(label + "未成功，不自动重试")


def prepare_audio(args, key, remaining, root):
    folder = args.transcribe
    python = folder / "vendor/dtk/.venv/bin/python"
    pipeline = folder / "scripts/douyin_pipeline.py"
    check(
        all(x.is_file() for x in (python, pipeline)),
        "缺少已安装的 douyin-transcribe",
    )
    check(
        folder.name == "douyin-transcribe"
        and pipeline.resolve().parent == folder.resolve() / "scripts",
        "请核对本机转写工具的安装路径",
    )
    check(shutil.which("ffmpeg") and shutil.which("ffprobe"), "缺少 FFmpeg 或 ffprobe")

    script = [python, "-B", pipeline]
    run_tool(
        [
            *script,
            "collect",
            "https://www.douyin.com/video/" + key,
            root,
            "--count",
            "1",
            "--profile",
            args.profile,
        ],
        "读取作品元数据",
        90,
    )
    duration = speech_manifest(root, key)
    check(0 < duration <= remaining, "超出本批授权时长")
    run_tool([*script, "download", root, "--profile", args.profile], "下载或提取音频", 300)
    audio = root / key / "audio.wav"
    actual = audio_seconds(audio)
    check(0 < actual <= remaining and abs(actual - duration) < 2, "音频时长超限或不符")
    return audio, actual


def companion(args, key, remaining, root_dir):
    # Explicit path to a trusted companion, never from an imported record.
    check(cached(root_dir, key) is None, "已有云端请求，勿重复计费")
    folder = args.transcribe
    python = folder / "vendor/dtk/.venv/bin/python"
    asr = folder.parent / "cloud-asr/scripts/cloud_asr.py"
    check(
        asr.is_file() and asr.resolve().parent == folder.parent.resolve() / "cloud-asr/scripts",
        "请核对 cloud-asr 安装路径",
    )
    url = os.environ.get("DASHSCOPE_ASR_ENDPOINT", "")
    target = urlsplit(url)
    check(
        target.scheme == "https"
        and target.hostname
        and target.port in (None, 443)
        and re.fullmatch(
            r"(?:[a-z0-9-]+\.)*dashscope(?:-intl|-us)?\.aliyuncs\.com", target.hostname
        )
        and not (target.username or target.password or target.query or target.fragment),
        "请明确配置本人可信的百炼 HTTPS 转写端点",
    )

    with tempfile.TemporaryDirectory(prefix="dy-speech-") as td:
        root = Path(td)
        audio, actual = prepare_audio(args, key, remaining, root)
        claims = root_dir / "speech-attempts"
        check(not claims.is_symlink(), "状态目录异常")
        claims.mkdir(exist_ok=True, mode=0o700)
        receipt = claims / (key + ".json")
        check(not receipt.exists(), "已有云转写尝试，先核对上次结果和账单")
        with receipt.open("x", encoding="utf8") as f:
            f.write(
                json.dumps(
                    {"state": "submitted_or_uncertain", "max_source_seconds": math.ceil(actual)}
                )
            )
        # Pass audio only, not the collector's account, title, author, or link.
        out = root / "asr"
        transcript = out / "transcript.json"
        code = run_tool(
            [
                python,
                "-B",
                asr,
                audio,
                "--output-dir",
                out,
                "--language",
                "zh",
                "--retries",
                "0",
                "--endpoint",
                url,
            ],
            "云转写",
            900,
            transcript=transcript,
        )
        data = speech_json(transcript, "转写 QA", 64_000_000)
        try:
            text = asr_text(data, audio, actual)
        except Problem:
            raise
        except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
            raise Problem("转写 QA 结果格式异常") from None
        check(code == 0, "云转写退出异常，先核对结果与用量")
        persist(
            receipt,
            {
                "state": "qa_pass",
                "item_id": key,
                "text": text,
                "digest": wiki.sha(text),
                "source_seconds": math.ceil(actual),
                "reported_billed_seconds": [x.get("billed_seconds") for x in data["chunks"]],
            },
        )
        return text, math.ceil(actual)


def inputs(args, count, lower, upper):
    if args.response:
        return unpack(json.loads(wiki.read(args.response, 32_000_000)))
    params = ["user", "favorites", "--count", str(count)]
    if lower:
        params += ["--min-time", str(lower)]
    if upper is not None:
        params += ["--max-time", str(upper)]
    return unpack(command(*params))


def collect(args, db):
    """Read a bounded set before any speech request or source mutation."""
    lower, upper = 0, None
    if args.day or args.yesterday:
        day = args.day or (datetime.now(args.zone).date() - timedelta(days=1)).isoformat()
        lower, upper = window(day, args.zone)
        check(0 <= lower < upper, "日期窗口无效")

    remaining = args.count
    pages, selected, details = 0, {}, set()
    reason = ""
    while remaining:
        # Bound requested slots, not only unique results. Never refill missing records.
        count = min(30, remaining) if args.live else remaining
        data = inputs(args, count, lower, upper)
        if args.live:
            bind(db)
        pages += 1
        remaining -= count
        previous = len(selected)
        rows = batch(data, count)
        current = set()
        for row in rows:
            key = row["item_id"]
            current.add(key)
            # A later occurrence may supply previously missing details.
            selected[key] = row | selected.get(key, {})
        for item in data.get("Items", []):
            key = str(((item.get("ItemInfo") or {}).get("BaseInfo") or {}).get("Id"))
            if key in current:
                details.add(key)

        if len(data["ItemIds"]) > count:
            reason = "返回数量超过本页上限，已截取"
            break
        more = data.get("HasMore")
        if type(more) not in (bool, int) or more not in (0, 1):
            reason = "无法确认是否还有下一页"
            break
        if not more:
            break
        if not remaining:
            reason = "仍有更早记录，达到授权请求上限"
            break
        if len(selected) == previous:
            reason = "本页没有新的作品编号"
            break
        # CLI bounds and cursor use microseconds. Never widen the authorized window.
        raw = data.get("Cursor")
        cursor = int(raw) if re.fullmatch(r"[0-9]{1,19}", str(raw)) else 0
        ceiling = upper if upper is not None else int(datetime.now().timestamp() * 1_000_000)
        if not lower < cursor < ceiling:
            reason = "分页游标缺失、越界或未前移"
            break
        upper = cursor
    if reason:
        print(reason + "。本批可能只覆盖部分收藏。")
    return list(selected.values()), details, {"pages": pages, "partial": bool(reason)}


def main():
    ap = argparse.ArgumentParser(
        description="把一个授权时间窗内选中的抖音收藏加入独立观点库", allow_abbrev=False
    )
    ap.add_argument("--wiki", required=True, type=Path)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="允许查询已登录账号的收藏")
    mode.add_argument("--response", type=Path, help="离线回放本人允许的收藏响应")
    period = ap.add_mutually_exclusive_group()
    period.add_argument("--date", dest="day", help="本地日历日 YYYY-MM-DD")
    period.add_argument("--yesterday", action="store_true", help="只查本地昨天")
    ap.add_argument("--count", type=int, help="本次请求上限 1–100，默认 10，在线每页最多 30")
    ap.add_argument("--bind-account", action="store_true", help="仅首次手动接入时确认当前 CLI 账号")
    ap.add_argument("--timezone", help="日历日所用 IANA 时区，如 Asia/Shanghai")
    ap.add_argument("--profile", help="用户已核对的本机 Chrome 配置名，仅转写时需要")
    ap.add_argument("--captions", type=Path, help="已选作品的同名 ID.srt、ID.vtt 或 ID.txt 文件夹")
    ap.add_argument(
        "--official-text", action="store_true", help="另外允许查询作品文字；可能仅限本人发布"
    )
    ap.add_argument("--transcribe", type=Path, help="可信的独立 douyin-transcribe 安装根目录")
    ap.add_argument("--allow-cloud-audio", action="store_true")
    ap.add_argument("--max-seconds", type=int, default=0, help="本批云转写原始音频总秒数上限")
    args = ap.parse_args()
    if args.day or args.yesterday:
        from zoneinfo import ZoneInfo

        check(args.timezone and args.count is not None, "按天查询必须提供 --timezone 和 --count")
        try:
            args.zone = ZoneInfo(args.timezone)
        except (KeyError, ValueError):
            raise Problem("时区不可用，请核对 IANA 时区与系统时区数据")
    if args.count is None:
        args.count = 10
    check(
        not (args.bind_account and (args.response or args.yesterday)),
        "绑定账号仅限首次手动在线使用",
    )
    if args.transcribe:
        check(
            args.profile and re.fullmatch("Default|Profile [0-9]+", args.profile),
            "应明确本人已核对的 --profile，例如 Default",
        )
    check(1 <= args.count <= 100, "每次限 1–100 条")
    check(
        not (
            args.response and (args.official_text or args.day or args.yesterday or args.transcribe)
        ),
        "离线回放不允许外部调用或日期参数",
    )
    check(
        (not args.transcribe and not args.allow_cloud_audio and not args.max_seconds)
        or (
            args.transcribe
            and args.transcribe.is_absolute()
            and args.allow_cloud_audio
            and 0 < args.max_seconds <= 3600
        ),
        "转写须同时指定可信绝对路径、--allow-cloud-audio 和 --max-seconds（1–3600）",
    )
    root = args.wiki.expanduser().absolute()
    check(
        root.resolve() != wiki.SKILL
        and wiki.SKILL not in root.resolve().parents
        and not root.is_symlink(),
        "请使用技能目录外的独立库",
    )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = root / ".wiki-lock"
    check(not lock.exists(), "库正在更新，稍后再试")
    lock.mkdir()
    try:
        db = wiki.load_with_lock(root)
        check(not db["demo"], "不能写入虚构演示库")
        old = copy.deepcopy(db)
        if args.live:
            bind(db, args.bind_account)
            if db != old:
                wiki.save(root, db, old)
                old = copy.deepcopy(db)
                print("已首次绑定账号。此前离线批次需按获准范围重新选入。")
        rows, details, coverage = collect(args, db)
        print(
            "本批作品 ID",
            len(rows),
            "有明细",
            len(details),
            "有标题",
            sum("title" in r for r in rows),
        )
        if not rows:
            print("0 条可处理记录，本批无来源变更；不代表没有收藏。")
            wiki.receipt("empty", [], **coverage)
            return
        remaining = args.max_seconds
        text_ok = args.official_text
        speech_ok = bool(args.transcribe)
        for row in rows:
            key = row["item_id"]
            original = db["sources"].get(key)
            if original:
                row.pop("title", None)
                if not original["available"] or original["cues"]:
                    row.pop("text", None)
                    continue
            if args.captions:
                for suffix in (".srt", ".vtt", ".txt"):
                    f = args.captions / (key + suffix)
                    if f.exists():
                        raw = wiki.read(f)
                        wiki.cues(raw, suffix)
                        row.pop("text", None)
                        # Keeping the original extension preserves timestamp parsing.
                        row["file"] = f.name
                        break
            if row.get("file") or row.get("text"):
                continue
            prior = cached(root, key) if args.live else None
            if prior is not None:
                if prior:
                    row["text"] = prior
                else:
                    print("已有未核对的转写尝试，本条暂停")
                continue
            if key not in details:
                continue
            if text_ok:
                text, note = platform_text(key)
                if text:
                    row["text"] = text
                    continue
                if note != "无可靠文字":
                    text_ok = False
                    speech_ok = False
                    print(note + "，本批停止查作品文字和云转写")
            if speech_ok and remaining > 0:
                if (root / "speech-attempts" / (key + ".json")).exists():
                    print("跳过已有云端请求记录的作品，请核对费用和状态")
                    continue
                try:
                    text, seconds = companion(args, key, remaining, root)
                    remaining -= seconds
                    row["text"] = text
                except (
                    Problem,
                    subprocess.SubprocessError,
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                ) as e:
                    print(
                        (str(e) if isinstance(e, Problem) else "转写返回异常")
                        + "，本批停止云转写，未完成项保持待补"
                    )
                    speech_ok = False
        if args.live:
            bind(db)
        with tempfile.TemporaryDirectory(prefix="dy-batch-") as folder:
            tmp = Path(folder)
            for row in rows:
                if row.get("file"):
                    (tmp / row["file"]).write_text(
                        wiki.read(args.captions / row["file"]), encoding="utf8"
                    )
            listing = tmp / "selected.json"
            listing.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")
            stats, ids = wiki.ingest(db, listing)
        token = wiki.register(db, ids)
        wiki.save(root, db, old)
        print(" · ".join(f"{k} {v}" for k, v in stats.items()))
        print(wiki.summary(wiki.scoped(db, ids)))
        print(
            "接下来用 queue --for-map --batch 本批编号 找待归纳材料，再读 map、用 grow 更新知识页。"
        )
        wiki.receipt(token, ids, **coverage)
    finally:
        lock.rmdir()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as e:
        sys.exit("未完成：" + str(e))
    except (
        KeyError,
        AttributeError,
        IndexError,
        ValueError,
        OSError,
        TypeError,
        subprocess.SubprocessError,
    ):
        sys.exit("未完成：请检查 CLI 授权、返回格式、路径或超时。未输出账户信息。")
