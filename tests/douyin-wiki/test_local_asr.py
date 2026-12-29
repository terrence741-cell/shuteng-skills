"""Mock MLX. No model, local login, GPU, media or network required."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

skill = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(skill / "scripts"))
import local_asr
import wiki


class LocalSpeech(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "私有标题.wav"
        self.audio.write_bytes(b"fake")
        self.model = self.root / "模型"
        self.model.mkdir()
        (self.model / "config.json").write_text("{}")
        weights = self.root / "blob"
        weights.write_bytes(b"weights")
        (self.model / "weights.npz").symlink_to(weights)
        self.engine = Mock()
        mods = patch.dict(sys.modules, mlx_whisper=SimpleNamespace(transcribe=self.engine))
        mods.start()
        self.addCleanup(mods.stop)

    def run_local(self, *segments):
        self.engine.return_value = {
            "segments": [dict(start=a, end=b, text=t) for a, b, t in segments]
        }
        return local_asr.transcribe(self.audio, 4.0, self.model)

    def test_times_and_prompt(self):
        result = self.run_local((0, 0, ""), (0.826, 1.5, " 甲 "), (1.5, 3, "乙"))
        self.assertEqual(result, "[00:00.826] 甲\n[00:01.500] 乙")
        self.assertEqual(wiki.cues(result, ".txt")[0]["ms"], 826)
        opts = self.engine.call_args.kwargs
        self.assertEqual(opts["path_or_hf_repo"], str(self.model.resolve()))
        self.assertEqual(opts["language"], "zh")
        self.assertFalse(opts["condition_on_previous_text"])
        self.assertNotIn("私有标题", opts["initial_prompt"])

    def test_missing_weights_or_remote_name_never_invokes_mlx(self):
        (self.root / "blob").unlink()
        for path in (self.model, Path("mlx-community/sample")):
            with self.assertRaises(wiki.Problem):
                local_asr.transcribe(self.audio, 4, path)
        self.engine.assert_not_called()

    def test_time_errors(self):
        for a, b in (
            (-1, 1),
            (0, 0),
            (1, 0),
            (4, 5),
            (0, 12),
            (float("nan"), 1),
            (1, float("inf")),
            ("0", 3),
            (False, 1),
        ):
            with self.assertRaises(wiki.Problem):
                self.run_local((a, b, "测试"))
        with self.assertRaises(wiki.Problem):
            self.run_local((2, 3, "甲"), (1, 2, "乙"))

    def test_empty_and_repeated(self):
        for segments in (
            [],
            [(0, 1, " ")],
            [(0, 1, "。。。")],
            [(0, 1, "复读。"), (1, 2, "复读"), (2, 3, "复读！")],
        ):
            with self.assertRaises(wiki.Problem):
                self.run_local(*segments)

    def test_failure_is_redacted_and_offline(self):
        observed = []

        def fail(*args, **kwargs):
            observed.append(os.environ.get("HF_HUB_OFFLINE"))
            raise RuntimeError("私有标题")

        self.engine.side_effect = fail
        with patch.dict(os.environ, HF_HUB_OFFLINE="0"):
            with self.assertRaises(wiki.Problem) as caught:
                self.run_local()
            self.assertNotIn("私有标题", str(caught.exception))
            self.assertEqual(observed, ["1"])
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "0")
