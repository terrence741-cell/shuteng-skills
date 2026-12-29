"""No account, Chrome, MLX or network required."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

skill = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(skill / "scripts"))
import browser_audio as media
import transcribe
import wiki

A, B = "71000000001", "71000000002"
AUDIO = "https://a.douyinvod.com/a?private"
VIDEO = "https://v.douyinvod.com/b?private"


class Browser(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / "lib"
        self.lib.mkdir()
        self.model = self.root / "model"
        self.model.mkdir()
        for name in ("weights.npz", "config.json"):
            (self.model / name).write_bytes(b"fixture")
        db = wiki.load(self.lib)
        for key in [B, A]:
            src = self.root / "in.json"
            src.write_text(json.dumps([dict(item_id=key)]))
            _, ids = wiki.ingest(db, src)
            self.token = wiki.register(db, ids)
        wiki.save(self.lib, db, {})
        self.detail = dict(
            aweme_id=A,
            video=dict(
                duration=12000,
                play_addr=dict(url_list=[VIDEO]),
                bit_rate_audio=[dict(audio_meta=dict(url_list=dict(main_url=AUDIO)))],
            ),
        )

    def test_same_video_and_approved_hosts_only(self):
        self.assertEqual(media.select(self.detail, A, 15), (12, [AUDIO, VIDEO]))
        with self.assertRaises(wiki.Problem):
            media.select(self.detail, B, 15)
        with self.assertRaises(wiki.Problem):
            media.select(self.detail, A, 11)
        for url in (
            "http://a.douyinvod.com/a",
            "https://douyinvod.com.evil.test/x",
            "https://evil.test/?douyinvod.com",
            "https://a.douyinvod.com:8443/a",
            "https://user@a.douyinvod.com/a",
            "file:///etc/passwd",
        ):
            self.assertFalse(media.allowed(url, "douyinvod.com"))
        self.assertFalse(media.allowed("https://fakedouyin.com", "douyin.com"))

    def test_subtitles_or_unavailable_stop(self):
        self.detail["video"]["subtitle_infos"] = [{"private": "not printed"}]
        with self.assertRaisesRegex(wiki.Problem, "字幕"):
            media.select(self.detail, A, 20)
        self.detail["video"] = {"duration": 12000}
        with self.assertRaises(wiki.Problem):
            media.select(self.detail, A, 20)

    def test_redirect_target_validated(self):
        with self.assertRaises(wiki.Problem):
            media.MediaRedirect().redirect_request(
                None, None, 302, None, None, "https://evil.test/a"
            )

    def call(self, key=A, token=None, profile="Default", extra=()):
        cmd = [
            "transcribe",
            "--wiki",
            str(self.lib),
            "--batch",
            token or self.token,
            "--id",
            key,
            "--profile",
            profile,
            "--max-seconds",
            "15",
            "--model",
            str(self.model),
            *extra,
        ]
        out = io.StringIO()
        with patch.object(sys, "argv", cmd), contextlib.redirect_stdout(out):
            transcribe.main()
        return out.getvalue()

    def test_out_of_scope_and_existing_skip_before_browser(self):
        with patch.object(media, "prepare") as browser:
            for kwargs in (
                dict(key=B),
                dict(token="empty"),
                dict(profile="../Default"),
                dict(token="bad"),
            ):
                with self.assertRaises(wiki.Problem):
                    self.call(**kwargs)
            browser.assert_not_called()

    def test_local_single_to_wiki_replay(self):
        with patch.object(
            media, "prepare", return_value=(self.root / "a.wav", 12)
        ) as browser, patch.object(
            transcribe.local_asr, "transcribe", return_value="[00:01.200] 先看样稿"
        ) as model:
            receipt = json.loads(self.call().splitlines()[-1])
            self.assertEqual(receipt["ids"], [A])
            db = wiki.load(self.lib)
            self.assertEqual(wiki.stage(db, A), "待提炼")
            self.assertEqual(db["sources"][A]["cues"][0]["ms"], 1200)
            self.assertEqual(wiki.stage(db, B), "待补文字")
            self.assertFalse((self.lib / "speech-attempts").exists())
            self.call(token=receipt["batch"])
            self.assertEqual(browser.call_count, 1)
            self.assertEqual(model.call_count, 1)

    def test_failure_keeps_original(self):
        before = (self.lib / "wiki.json").read_bytes()
        with patch.object(
            media, "prepare", side_effect=wiki.Problem("页面不允许访问")
        ), patch.object(transcribe.local_asr, "transcribe") as model:
            with self.assertRaises(wiki.Problem):
                self.call()
            model.assert_not_called()
        self.assertEqual(before, (self.lib / "wiki.json").read_bytes())
        self.assertFalse((self.lib / ".wiki-lock").exists())

    def test_block_preload_and_external_navigation(self):
        for kind, url, nav in [
            ("media", VIDEO, False),
            ("fetch", AUDIO, False),
            ("document", "https://elsewhere.example", True),
            ("media", "https://www.douyin.com/file", False),
        ]:
            self.assertFalse(media.permit_request(kind, url, nav))
        self.assertTrue(media.permit_request("document", "https://www.douyin.com/video/" + A, True))
        self.assertTrue(media.permit_request("xhr", "https://www.douyin.com/path", False))

    def test_first_result_retained_when_second_fails(self):
        db = wiki.load(self.lib)
        old = wiki.load(self.lib)
        both = wiki.register(db, [A, B])
        wiki.save(self.lib, db, old)
        with patch.object(
            media, "prepare", side_effect=[(self.root / "a.wav", 10), wiki.Problem("受限")]
        ), patch.object(
            transcribe.local_asr, "transcribe", return_value="[00:02] 对照确认"
        ), self.assertRaisesRegex(
            wiki.Problem, "受限"
        ):
            self.call(token=both, extra=("--id", B))
        db = wiki.load(self.lib)
        self.assertEqual(wiki.stage(db, A), "待提炼")
        self.assertEqual(wiki.stage(db, B), "待补文字")
        self.assertIn("机器稿", wiki.label(db["sources"][A]))
        src = self.root / "repeat.json"
        src.write_text(json.dumps([dict(item_id=A)]))
        stats, _ = wiki.ingest(db, src)
        self.assertEqual(stats["未变"], 1)
        self.assertEqual(db["sources"][A]["text_origin"], "mlx-whisper")
