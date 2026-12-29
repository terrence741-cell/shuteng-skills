"""Check one explicitly authorized video's media locally, without invoking cloud ASR."""

import argparse, os, re, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync
import wiki
from wiki import check, Problem


def main():
    parser = argparse.ArgumentParser(
        description="单条作品取音频检查，联网读取，不上传音频", allow_abbrev=False
    )
    parser.add_argument("--wiki", type=Path, required=True)
    parser.add_argument("--batch", action="append", required=True)
    parser.add_argument("--id", action="append", required=True)
    parser.add_argument(
        "--transcribe", type=Path, required=True, help="可信 douyin-transcribe 绝对路径"
    )
    parser.add_argument("--profile", required=True)
    parser.add_argument("--max-seconds", type=int, required=True)
    args = parser.parse_args()
    check(len(args.batch) == len(args.id) == 1, "每次只核验一个批次的一条作品")
    key = args.id[0]
    check(re.fullmatch("[0-9]{5,24}", key), "请提供数字作品编号")
    check(args.transcribe.is_absolute(), "请指定可信工具的绝对路径")
    check(re.fullmatch("Default|Profile [0-9]+", args.profile), "请先核对浏览器账号配置")
    check(0 < args.max_seconds <= 3600, "请指定 1–3600 秒内的时长上限")
    root = args.wiki.expanduser().absolute()
    db = wiki.load(root)
    check(key in wiki.selection(db, args.batch[0]), "作品不在本批次")
    source = db["sources"][key]
    check(source["available"] and not source["cues"], "仅核验可用且待补文字的来源")
    check(sync.cached(root, key) is None, "已有转写记录，请先核对")
    with tempfile.TemporaryDirectory(prefix="dy-probe-") as folder:
        _, duration = sync.prepare_audio(args, key, args.max_seconds, Path(folder))
    print(f"作品编号已核对，未检测到字幕标记，音频 {duration:.2f} 秒。未调用云转写，未写入资料库。")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as exc:
        sys.exit("未完成：" + str(exc))
    except (KeyError, AttributeError, IndexError, ValueError, OSError, TypeError):
        sys.exit("未完成：请检查库、工具安装和返回格式。")
