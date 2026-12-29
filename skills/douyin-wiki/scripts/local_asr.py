"""Local-only Chinese speech recognition with an existing MLX Whisper snapshot."""

import math
import os
from pathlib import Path

import wiki


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_model(model: Path):
    # Existing HF snapshots use symlinks to cached weight blobs.
    try:
        wiki.check(
            model.is_absolute()
            and (model / "config.json").is_file()
            and any(
                (model / f).is_file() and (model / f).stat().st_size
                for f in ("weights.safetensors", "weights.npz")
            ),
            "请指定已下载的 MLX Whisper 本地模型目录，需含配置与权重",
        )
    except (OSError, AttributeError, TypeError, RuntimeError):
        raise wiki.Problem("请核对 MLX Whisper 本地模型目录") from None


def _format(segments, duration):
    wiki.check(isinstance(segments, list) and segments, "未识别到有效语音")
    lines = []
    previous = -1
    last, repeats = "", 0
    for seg in segments:
        # MLX emits empty placeholders for discarded zero-length segments.
        if not seg["text"].strip():
            continue
        a, b = seg["start"], seg["end"]
        wiki.check(
            _number(a) and _number(b) and 0 <= a < duration and a < b <= duration + 1,
            "本地转写时间超出音频范围，请复核",
        )
        ms = round(a * 1000)
        wiki.check(ms > previous, "本地转写时间重复或倒序，请复核")
        previous = ms
        text = wiki.clean(seg["text"], 8000)
        key = "".join(c for c in wiki.normalized(text) if c.isalnum())
        wiki.check(key, "本地转写有无效段落，请复核")
        repeats = repeats + 1 if key == last else 1
        wiki.check(repeats < 3, "本地转写连续复读，请复核")
        last = key
        lines.append(f"[{wiki.stamp(ms)}] {text}")
    wiki.check(lines, "未识别到有效语音")
    return "\n".join(lines)


def transcribe(audio: Path, duration: float, model: Path) -> str:
    """Recognize one previously checked 16 kHz mono WAV in a dedicated worker process."""
    check_model(model)
    old = os.environ.get("HF_HUB_OFFLINE")
    try:
        wiki.check(_number(duration) and duration > 0, "音频时长无效")
        wiki.check(audio.is_file() and not audio.is_symlink(), "缺少本地音频")
        os.environ["HF_HUB_OFFLINE"] = "1"
        import mlx_whisper

        out = mlx_whisper.transcribe(
            str(audio.resolve(strict=True)),
            path_or_hf_repo=str(model.resolve(strict=True)),
            language="zh",
            verbose=None,
            initial_prompt="以下是中文口播。",
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            compression_ratio_threshold=2.4,
        )
        return _format(out["segments"], duration)
    except wiki.Problem:
        raise
    except ImportError:
        raise wiki.Problem("请在 Apple 芯片 Mac 上安装本地 mlx-whisper 及其依赖") from None
    except Exception:
        raise wiki.Problem("本地转写失败，请核对音频、模型和运行环境") from None
    finally:
        if old is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = old
