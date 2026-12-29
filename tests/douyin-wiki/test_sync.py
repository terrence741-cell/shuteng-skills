import json, unittest, sys, os, tempfile, hashlib, subprocess
from unittest.mock import patch
from pathlib import Path

skill = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(skill / "scripts"))
import sync as s

A = 7123456789012345678
B = A + 1


def packet():
    return {
        "err_no": 0,
        "data": {
            "ItemIds": [A, B],
            "Items": [
                {
                    "ItemInfo": {
                        "BaseInfo": {
                            "Id": A,
                            "ItemTitle": "示例",
                            "Caption": "文案不能当字幕",
                            "CreateTime": 1300000000,
                        },
                        "MarkerInfo": {"IsCollected": True},
                    }
                }
            ],
            "Cursor": 1700000000000000,
            "HasMore": True,
        },
    }


class Sync(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        self.db = self.root / "library"
        self.raw = self.root / "fake.json"
        self.raw.write_text(json.dumps(packet()))

    def call(self, *extra, ok=True):
        r = subprocess.run(
            [
                sys.executable,
                "-IBS",
                str(skill / "scripts/sync.py"),
                "--wiki",
                str(self.db),
                "--response",
                str(self.raw),
                *extra,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_selection(self):
        self.call("--count", "1")
        db = s.wiki.load(self.db)
        self.assertEqual(list(db["sources"]), [str(A)])
        self.assertFalse(db["sources"][str(A)]["cues"])
        self.assertNotIn("文案不能当字幕", str(db))

    def test_incremental(self):
        self.call()
        self.assertEqual(len(s.wiki.load(self.db)["sources"]), 2)
        p = self.db / "wiki.json"
        prev = p.read_bytes()
        self.call()
        self.assertEqual(p.read_bytes(), prev)
        sub = self.root / "sub"
        sub.mkdir()
        (sub / (str(A) + ".srt")).write_text("1\n00:02:17,800 --> 00:02:20,600\n先写验收标准。")
        self.call("--captions", str(sub))
        db = s.wiki.load(self.db)
        self.assertEqual(db["sources"][str(A)]["cues"][0]["ms"], 137800)
        self.assertEqual(s.wiki.stage(db, str(A)), "待提炼")
        self.assertEqual(s.wiki.stage(db, str(B)), "待补文字")

    def test_bad(self):
        self.raw.write_text('{"err_no":28001007,"data":{"ItemIds":[]}}')
        self.call(ok=False)
        self.assertFalse((self.db / "wiki.json").exists())

    def test_empty(self):
        self.raw.write_text('{"err_no":0,"data":{"ItemIds":[],"Items":[],"HasMore":false}}')
        self.assertIn("0", self.call())

    def test_restricted(self):
        with patch.object(s, "command", return_value={"ok": False, "data": {"err_no": 28001007}}):
            self.assertEqual(s.platform_text(str(A)), ("", "仅本人作品"))

    def test_window(self):
        a, b = s.window("2026-12-26")
        self.assertEqual(b - a, 86400000000)
        self.assertGreater(a, 10**15)

    def test_fake_asr(self):
        audio = self.root / "audio.wav"
        audio.write_bytes(b"fixture")
        rec = {
            "schema_version": "cloud-asr.v1",
            "qa": {"status": "pass"},
            "text": "核对交付",
            "source": {"sha256": hashlib.sha256(audio.read_bytes()).hexdigest(), "duration": 6},
            "chunks": [{"status": "succeeded"}],
            "segments": [{"start": 0.8, "end": 5.6, "text": "核对交付"}],
        }
        self.assertEqual(s.asr_text(rec, audio, 6), "[00:00.800] 核对交付")
        for status in ("warn", "fail"):
            rec["qa"]["status"] = status
            with self.assertRaises(s.wiki.Problem):
                s.asr_text(rec, audio, 6)

    def test_no_implicit_external(self):
        self.call("--official-text", ok=False)
        self.call("--transcribe", ok=False)
        self.assertFalse((self.db / "wiki.json").exists())

    def test_private_workflow(self):
        sub = self.root / "sub"
        sub.mkdir()
        (sub / (str(A) + ".txt")).write_text("02:17 派活先写清验收标准。")
        (sub / (str(B) + ".txt")).write_text("[00:30] 先看一行样稿。")
        batch = json.loads(self.call("--captions", str(sub)).splitlines()[-1])["batch"]

        def wiki(*args):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-IBS",
                    str(skill / "scripts/wiki.py"),
                    "--wiki",
                    str(self.db),
                    *args,
                    "--batch",
                    batch,
                ],
                text=True,
            )

        self.assertIn("待提炼 2", wiki("queue", "--evidence"))
        cards = [
            dict(
                question="怎么派活",
                answer="约定标准和首次样稿。",
                points=[
                    dict(source=str(A), quote="派活先写清验收标准。", idea="确认目标"),
                    dict(source=str(B), quote="先看一行样稿。", idea="先校准"),
                ],
            )
        ]
        file = self.root / "cards.json"
        file.write_text(json.dumps(cards))
        self.assertIn("已入库 2", wiki("compose", str(file)))
        self.assertIn("02:17", wiki("ask", "派活"))
        self.assertIn("怎么派活", wiki("topics"))
        self.assertIn("未变 2", self.call())
        self.assertIn("来源失效", wiki("mark", str(B), "unavailable"))
        self.assertIn("待复核", wiki("queue"))

    def test_fake_chain(self):
        from types import SimpleNamespace

        folder = self.root / "douyin-transcribe"
        scripts = [
            folder / "vendor/dtk/.venv/bin/python",
            folder / "scripts/douyin_pipeline.py",
            folder.parent / "cloud-asr/scripts/cloud_asr.py",
        ]
        for f in scripts:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
        self.db.mkdir()
        calls = []

        def fake(args, **kw):
            self.assertNotIn("--direct", args)
            if args[2].endswith("douyin_pipeline.py"):
                calls.append(args[3])
                if args[3] == "collect":
                    path = Path(args[5])
                    (path / "manifest.json").write_text(
                        json.dumps(
                            dict(
                                schema_version="douyin-collection.v1",
                                videos=[
                                    dict(
                                        aweme_id=str(A),
                                        duration_ms=3000,
                                        has_subtitle_metadata=False,
                                    )
                                ],
                            )
                        )
                    )
                else:
                    dest = Path(args[4]) / str(A)
                    dest.mkdir()
                    (dest / "audio.wav").write_bytes(b"fake")
            else:
                self.assertNotIn("--context", args)
                calls.append("asr")
                dest = Path(args[args.index("--output-dir") + 1])
                dest.mkdir()
                tr = {
                    "schema_version": "cloud-asr.v1",
                    "source": {"duration": 3, "sha256": hashlib.sha256(b"fake").hexdigest()},
                    "qa": {"status": "pass"},
                    "text": "测试",
                    "chunks": [{"status": "succeeded"}],
                    "segments": [{"start": 1, "end": 2, "text": "测试"}],
                }
                (dest / "transcript.json").write_text(json.dumps(tr))
            return SimpleNamespace(returncode=0)

        with patch.object(s.subprocess, "run", side_effect=fake), patch.object(
            s.subprocess, "check_output", return_value=b"3"
        ), patch.object(s.shutil, "which", return_value="yes"), patch.dict(
            os.environ, {"DASHSCOPE_ASR_ENDPOINT": "https://dashscope.aliyuncs.com"}
        ):
            self.assertEqual(
                s.companion(
                    SimpleNamespace(transcribe=folder, profile="Default"), str(A), 4, self.db
                ),
                ("[00:01] 测试", 3),
            )
            self.assertEqual(calls, ["collect", "download", "asr"])
            with self.assertRaises(s.wiki.Problem):
                s.companion(SimpleNamespace(transcribe=folder), str(A), 4, self.db)
            self.assertEqual(calls.count("asr"), 1)
            self.assertEqual(s.cached(self.db, str(A)), "[00:01] 测试")

    def test_account(self):
        db = {}
        status = {"ok": True, "data": {"logged_in": True, "open_id": "user-a"}}
        with patch.object(s, "command", return_value=status):
            with self.assertRaises(s.wiki.Problem):
                s.bind(db)
            s.bind(db, True)
            s.bind(db)
            self.assertNotIn("user-a", str(db))
            status["data"]["open_id"] = "user-b"
            with self.assertRaises(s.wiki.Problem):
                s.bind(db, True)

    def test_restrict_stops_asr(self):
        argv = [
            "sync",
            "--live",
            "--wiki",
            str(self.db),
            "--bind-account",
            "--official-text",
            "--transcribe",
            str(self.root / "douyin-transcribe"),
            "--profile",
            "Default",
            "--allow-cloud-audio",
            "--max-seconds",
            "10",
        ]
        with patch.object(sys, "argv", argv), patch.object(
            s,
            "command",
            return_value={"ok": True, "data": {"logged_in": True, "open_id": "user-a"}},
        ), patch.object(s, "inputs", return_value=packet()["data"]), patch.object(
            s, "platform_text", return_value=("", "仅本人作品")
        ), patch.object(
            s, "companion"
        ) as mock:
            s.main()
            mock.assert_not_called()

    def test_daily(self):
        argv = ["sync", "--live", "--wiki", str(self.db), "--yesterday"]
        with patch.object(sys, "argv", argv), patch.object(s, "command") as mock:
            with self.assertRaises(s.wiki.Problem):
                s.main()
            mock.assert_not_called()

    def test_empty_not_account(self):
        with patch.object(
            s,
            "command",
            return_value={"ok": True, "data": {"err_no": 0, "data": {"high_quality_text": "原文"}}},
        ):
            self.assertEqual(s.platform_text(str(A))[0], "原文")


if __name__ == "__main__":
    unittest.main()
