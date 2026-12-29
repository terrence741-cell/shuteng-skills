"""Optional Chrome + local MLX transcription for selected items from one Wiki receipt."""

import argparse
import copy
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_audio
import local_asr
import sync
import wiki
from wiki import Problem, check


def selected(db, token, keys, root):
    ids = wiki.selection(db, token)
    check(ids and set(keys).issubset(ids), "只能处理本批次内指定的作品")
    for k in keys:
        check(re.fullmatch("[0-9]{5,24}", k), "本地识别需要数字作品 ID")
        check(db["sources"][k]["available"], "来源已失效，请先复核")
        if not db["sources"][k]["cues"]:
            check(sync.cached(root, k) is None, "存在云转写记录，请先核对")
    return ids


def main():
    p = argparse.ArgumentParser(
        description="授权读取指定抖音视频，在本机转写并补入当前批次", allow_abbrev=False
    )
    p.add_argument("--wiki", type=Path, required=True)
    p.add_argument("--batch", action="append", required=True)
    p.add_argument("--id", action="append", required=True, help="每条授权作品指定一次，最多 30 条")
    p.add_argument("--profile", required=True, help="本人核对过的 macOS Chrome 配置")
    p.add_argument("--model", type=Path, required=True, help="本地 MLX Whisper 模型的绝对目录")
    p.add_argument("--max-seconds", type=int, required=True, help="本次允许的原始音频总秒数")
    args = p.parse_args()
    check(len(args.batch) == 1, "仅接受一个批次")
    check(re.fullmatch(r"Default|Profile [0-9]+", args.profile), "请核对 Chrome 配置")
    check(0 < args.max_seconds <= 3600 and 1 <= len(args.id) <= 30, "本次限 1–30 条，1–3600 秒")
    root = args.wiki.expanduser().absolute()
    check(
        root.resolve() != wiki.SKILL and wiki.SKILL not in root.resolve().parents, "库须放在技能外"
    )
    keys = list(dict.fromkeys(args.id))
    db = wiki.load(root)
    token = args.batch[0]
    ids = selected(db, token, keys, root)
    remaining = args.max_seconds
    done = []
    for n, key in enumerate(keys, 1):
        if db["sources"][key]["cues"]:
            print(f"第 {n} 条已有原文，跳过")
            continue
        local_asr.check_model(args.model)
        check(remaining > 0, "已达到本次时长上限，剩余项未处理")
        with tempfile.TemporaryDirectory(prefix="wiki-local-") as tmp:
            audio, duration = browser_audio.prepare(key, args.profile, remaining, Path(tmp))
            text = local_asr.transcribe(audio, duration, args.model)
            remaining -= math.ceil(duration)
        db, token = store_one(root, token, key, text)
        done.append(key)
        print(f"第 {n} 条本地识别完成，{duration:.2f} 秒，{len(text.splitlines())} 段")
        print(f"单条已保存，续办批次 {token}", flush=True)
    print(wiki.summary(wiki.scoped(db, ids)))
    if done:
        print("本机识别稿待核对，请使用新批次阅读上下文，复核后再提炼。")
    wiki.receipt(token, ids, transcribed=done)


def store_one(root, token, key, text):
    # Never hold a file lock during Chrome, ffmpeg or MLX. Recheck the receipt under lock.
    lock = root / ".wiki-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise Problem("库正在更新，暂未写入") from None
    try:
        db = wiki.load_with_lock(root)
        ids = selected(db, token, [key], root)
        old = copy.deepcopy(db)
        with tempfile.TemporaryDirectory(prefix="wiki-text-") as tmp:
            path = Path(tmp) / "local.json"
            path.write_text(
                json.dumps([dict(item_id=key, text=text)], ensure_ascii=False), encoding="utf8"
            )
            wiki.ingest(db, path, allowed={key})
        db["sources"][key]["text_origin"] = "mlx-whisper"
        token = wiki.register(db, ids)
        wiki.save(root, db, old)
        return db, token
    finally:
        lock.rmdir()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as exc:
        sys.exit("未完成：" + str(exc))
    except (
        OSError,
        ValueError,
        KeyError,
        AttributeError,
        IndexError,
        TypeError,
        subprocess.SubprocessError,
    ):
        sys.exit("未完成：请检查资料库、工具安装、网络与权限。")
