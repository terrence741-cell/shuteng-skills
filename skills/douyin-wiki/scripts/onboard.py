"""Resumable first-run settings. Never logs in, fetches media or installs a schedule."""

import argparse
import copy
from datetime import date
from importlib.util import find_spec
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync
import wiki
from wiki import check, Problem

FORMAT = "douyin-wiki/preferences-1"
FIELDS = {
    "wiki",
    "mode",
    "speech",
    "model",
    "profile",
    "browser_confirmed",
    "max_seconds",
    "date",
    "timezone",
    "count",
    "schedule",
    "time",
}


def state(step, prompt, **details):
    return dict(step=step, prompt=prompt, **details)


def path_arg(value):
    path = Path(value).expanduser()
    check(
        path.is_absolute() and not path.is_symlink() and ".." not in path.parts,
        "请选择绝对路径，不能使用软链接或上级跳转",
    )
    check(
        wiki.SKILL not in path.resolve().parents and path.resolve() != wiki.SKILL,
        "请把资料和偏好放在技能目录外",
    )
    return path


def validate(p):
    check(set(p) <= FIELDS, "偏好中有未知字段，请使用新的配置文件")
    for name, value in p.items():
        if name in ("count", "max_seconds"):
            check(
                type(value) is int and 1 <= value <= (100 if name == "count" else 3600),
                "条数限 1–100，时长限 1–3600 秒",
            )
        elif name == "browser_confirmed":
            check(type(value) is bool and "profile" in p, "请先明确 Chrome 配置")
        else:
            check(type(value) is str and value.isprintable() and value, "偏好字段异常")
    if "profile" in p:
        check(re.fullmatch(r"Default|Profile [0-9]+", p["profile"]), "请使用 Chrome 配置名")
    for name, choices in (
        ("mode", ("cli", "offline")),
        ("schedule", ("daily", "manual")),
        ("speech", ("none", "local")),
    ):
        if name in p:
            check(p[name] in choices, "不支持的偏好")
    if "model" in p:
        check(Path(p["model"]).is_absolute(), "模型目录应使用绝对路径")
    if "date" in p:
        check(date.fromisoformat(p["date"]).isoformat() == p["date"], "日期应为 YYYY-MM-DD")
    if "time" in p:
        check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", p["time"]), "时间应为 24 小时制 HH:MM")
    if "timezone" in p:
        ZoneInfo(p["timezone"])


def cli_step(db):
    if not shutil.which("douyin-open-cli"):
        return state("cli", "没有找到官方抖音 CLI。按官方指南安装，或改用离线清单。")
    try:
        response = sync.command("auth", "status")
    except (OSError, Problem, subprocess.SubprocessError):
        return state("cli", "无法核对 CLI 状态，请检查安装与权限。")
    d = response.get("data") or {}
    if (
        response.get("ok") is not True
        or not d.get("open_id")
        or d.get("scope_metadata_missing")
        or "user.video.engagement.records" in (d.get("missing_scopes") or [])
        or (d.get("logged_in") is not True and d.get("credential_status") != "expired")
    ):
        return state("login", "请本人使用官方 CLI 扫码登录并核对收藏权限，完成后继续。")
    account = db.get("account")
    if account and account["fingerprint"] != wiki.sha(account["salt"] + "|" + d["open_id"]):
        return state("account", "当前 CLI 账号与库绑定不一致。请核对账号或另建独立库。")


def local_missing():
    missing = []
    if sys.platform != "darwin" or platform.machine() != "arm64":
        missing.append("Apple 芯片 Mac")
    if not any(
        (d / "Google Chrome.app").is_dir()
        for d in (Path("/Applications"), Path.home() / "Applications")
    ):
        missing.append("Chrome")
    missing.extend(s for s in ("ffmpeg", "ffprobe") if not shutil.which(s))
    missing.extend(
        s for s in ("playwright", "yt_dlp", "certifi", "mlx_whisper") if not find_spec(s)
    )
    return missing


def speech_step(p):
    if "speech" not in p:
        return state("speech", "遇到没有文字的视频，要使用本机转写，还是先只收已有字幕？")
    if p["speech"] == "none":
        return None
    missing = local_missing()
    if missing:
        return state(
            "dependencies", "请先按本机转写说明补齐环境，或暂时只用已有字幕。", missing=missing
        )
    if "profile" not in p:
        return state("profile", "请指定本人已核对的 Chrome 配置名，例如 Default。")
    if not p.get("browser_confirmed"):
        return state("browser", "转写工具会在本机读取所选 Chrome 配置的 Cookie 库，再筛选抖音域。建议使用专用配置。确认本人已登录且视频可播放后，是否允许读取？也可只用已有字幕。")
    try:
        import local_asr

        local_asr.check_model(Path(p.get("model", "")))
    except Problem:
        return state("model", "请指定已下载的 MLX Whisper 模型目录。")
    if "max_seconds" not in p:
        return state("max_seconds", "每次允许本机转写的总时长上限是多少秒？")


def next_step(p, db):
    if "wiki" not in p:
        return state("wiki", "抖音知识库放在哪个文件夹？可选普通目录或笔记仓库内的独立子目录。")
    if "mode" not in p:
        return state("mode", "从本人抖音收藏读取，还是导入已选的离线清单？")
    live = p["mode"] == "cli"
    if live:
        step = cli_step(db)
        if step:
            return step
    step = speech_step(p)
    if step:
        return step
    if live:
        if "count" not in p:
            return state("count", "首次导入多少条？可选最近 10 条、50 条或指定日期内的数量上限。")
        if "schedule" not in p:
            return state("schedule", "以后要手动更新，还是计划每天更新？")
        if ("date" in p or p["schedule"] == "daily") and "timezone" not in p:
            return state("timezone", "按哪个时区计算日期？例如 Asia/Shanghai。")
        if p["schedule"] == "daily" and "time" not in p:
            return state("time", "希望每天几点处理昨天的收藏？")
    return None


def initialize(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = root / ".wiki-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise Problem("库正在更新，请稍后再试") from None
    try:
        db = wiki.load_with_lock(root)
        check(not db["demo"], "演示库请另选目录")
        wiki.save(root, db, copy.deepcopy(db), force=True)
    finally:
        lock.rmdir()


def ready(p, db):
    bound = bool(db.get("account"))
    result = state(
        "ready",
        "偏好已就绪。按已授权范围执行，日程偏好不代表任务已启用。",
        settings=p,
        bound=bound,
        scheduled=False,
    )
    if p["mode"] == "cli":
        base = ["scripts/sync.py", "--wiki", p["wiki"], "--live", "--count", str(p["count"])]
        result["update_argv"] = base
        result["first_argv"] = base + (
            ["--date", p["date"], "--timezone", p["timezone"]] if "date" in p else []
        )
        if bound and p["schedule"] == "daily":
            result["daily_argv"] = base + ["--yesterday", "--timezone", p["timezone"]]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--config", default=str(Path.home() / ".config/douyin-wiki/preferences.json")
    )
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--wiki")
    parser.add_argument("--mode", choices=["cli", "offline"])
    parser.add_argument("--speech", choices=["none", "local"])
    parser.add_argument("--browser-confirmed", action="store_true", default=None)
    parser.add_argument("--count", type=int)
    parser.add_argument("--max-seconds", type=int)
    parser.add_argument("--schedule", choices=["daily", "manual"])
    period = parser.add_mutually_exclusive_group()
    period.add_argument("--date")
    period.add_argument("--latest", action="store_true")
    for opt in ("profile", "model", "timezone", "time"):
        parser.add_argument("--" + opt)
    args = parser.parse_args()
    config = path_arg(args.config)
    prev = {}
    if config.exists():
        prev = json.loads(wiki.read(config, 16000))
        check(
            isinstance(prev, dict)
            and prev.get("format") == FORMAT
            and type(prev.get("initialized")) is bool
            and isinstance(prev.get("settings"), dict),
            "请使用专用配置文件，勿覆盖已有文件",
        )
    before = prev.get("settings", {})
    validate(before)
    p = dict(before)
    if args.wiki:
        args.wiki = str(path_arg(args.wiki))
        check(before.get("wiki", args.wiki) == args.wiki, "切换资料库请指定另一个 --config 文件")
    if args.latest:
        p.pop("date", None)
    if args.profile and args.profile != p.get("profile"):
        p.pop("browser_confirmed", None)
    if args.mode == "offline":
        for k in ("date", "count", "schedule", "time", "timezone"):
            p.pop(k, None)
    if args.speech == "none":
        for k in ("profile", "model", "max_seconds", "browser_confirmed"):
            p.pop(k, None)
    if args.schedule == "manual":
        p.pop("time", None)
    p.update({k: v for k, v in vars(args).items() if k in FIELDS and v is not None})
    validate(p)
    check(
        p.get("mode") != "offline"
        or not ({"date", "count", "schedule", "time", "timezone"} & p.keys()),
        "离线清单由用户手动选择，不接受在线读取参数",
    )
    check(
        p.get("speech") != "none"
        or not ({"profile", "model", "max_seconds", "browser_confirmed"} & p.keys()),
        "未启用本地转写，不能设置浏览器和模型",
    )
    db = {}
    initialized = prev.get("initialized", False) and p == before
    if "wiki" in p:
        root = path_arg(p["wiki"])
        check(
            root.resolve() != config.resolve() and root.resolve() not in config.resolve().parents,
            "请将配置放在库外",
        )
        db = wiki.load(root)
        check(not db["demo"], "请勿绑定演示库")
        check(
            not prev.get("initialized") or (root / "wiki.json").is_file(),
            "原库缺失，请先核对文件夹",
        )
    result = next_step(p, db)
    if not result:
        if args.init and not initialized:
            initialize(root)
            initialized = True
        if initialized:
            result = ready(p, db)
        else:
            result = state(
                "init",
                "将初始化独立知识库。AI 会按内容维护主题，复用已授权的主题摘要，不自动读取批次外原文。",
            )
    if p and (p != before or initialized != prev.get("initialized")):
        config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        sync.persist(config, dict(format=FORMAT, settings=p, initialized=initialized))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as exc:
        sys.exit("未完成：" + str(exc))
    except (KeyError, TypeError, ValueError, OSError, AttributeError, RuntimeError):
        sys.exit("未完成：请检查日期、时区、文件路径、权限或偏好格式。")
