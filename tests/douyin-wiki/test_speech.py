"""Exercise speech failures with fake companion outputs only."""

import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

skill = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(skill / "scripts"))
import sync as s


class SpeechFailures(unittest.TestCase):
    key = "7123456789012345678"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "douyin-transcribe"
        self.args = SimpleNamespace(transcribe=folder, profile="Default")
        for f in (
            folder / "vendor/dtk/.venv/bin/python",
            folder / "scripts/douyin_pipeline.py",
            self.root / "cloud-asr/scripts/cloud_asr.py",
        ):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
        self.entry = dict(aweme_id=self.key, duration_ms=3000, has_subtitle_metadata=False)
        self.result = dict(schema_version="cloud-asr.v1", qa={"status": "warn"}, chunks=[])
        self.fault = None
        self.probe = b"3"
        self.calls = []

    def fake(self, argv, **kwargs):
        stage = argv[3] if argv[2].endswith("douyin_pipeline.py") else "asr"
        self.calls.append(stage)
        if stage == "collect":
            if self.fault == "missing":
                return subprocess.CompletedProcess(argv, 0, b"", b"")
            if self.fault == "http":
                return subprocess.CompletedProcess(
                    argv, 2, b'{"status":"failed","error":"HTTPError"}', b"HTTP 403 private"
                )
            path = Path(argv[5]) / "manifest.json"
            data = dict(schema_version="douyin-collection.v1", videos=[self.entry])
            path.write_text(json.dumps(data))
        elif stage == "download":
            if self.fault == "download":
                return subprocess.CompletedProcess(argv, 2, b"private", b"private")
            folder = Path(argv[4]) / self.key
            folder.mkdir()
            (folder / "audio.wav").write_bytes(b"fake")
        else:
            folder = Path(argv[argv.index("--output-dir") + 1])
            folder.mkdir()
            (folder / "transcript.json").write_text(json.dumps(self.result))
            if self.fault == "asr":
                return subprocess.CompletedProcess(argv, 2, b"private", b"HTTP 403 private")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    def fails(self, expected, steps):
        self.calls.clear()
        with patch.object(s.subprocess, "run", side_effect=self.fake), patch.object(
            s.subprocess, "check_output", return_value=self.probe
        ), patch.object(s.shutil, "which", return_value="fixture"), patch.dict(
            os.environ, {"DASHSCOPE_ASR_ENDPOINT": "https://dashscope.aliyuncs.com"}
        ), self.assertRaisesRegex(
            s.Problem, expected
        ) as caught:
            s.companion(self.args, self.key, 4, self.root)
        self.assertEqual(self.calls, ["collect", "download", "asr"][:steps])
        self.assertNotIn("private", str(caught.exception))
        self.assertNotIn("403", str(caught.exception))
        if steps == 3:
            self.assertEqual(s.cached(self.root, self.key), "")
            with self.assertRaisesRegex(s.Problem, "勿重复计费"):
                s.companion(self.args, self.key, 4, self.root)
        else:
            self.assertIsNone(s.cached(self.root, self.key))

    def test_metadata_http_without_code(self):
        self.fault = "http"
        self.fails("元数据.*HTTPError.*状态码", 1)

    def test_error_event_after_browser_status_is_redacted(self):
        result = subprocess.CompletedProcess(
            [], 2, b'{"note":"private"}\n{"error":"HTTPError"}\n', b""
        )
        with patch.object(s.subprocess, "run", return_value=result), self.assertRaisesRegex(
            s.Problem, "HTTPError"
        ) as exc:
            s.run_tool(["fixture"], "读取作品元数据", 10)
        self.assertNotIn("private", str(exc.exception))

    def test_malformed_metadata(self):
        self.entry = None
        self.fails("元数据", 1)

    def test_missing_manifest(self):
        self.fault = "missing"
        self.fails("元数据", 1)

    def test_subtitle_present_or_unknown(self):
        self.entry["has_subtitle_metadata"] = True
        self.fails("检测到字幕", 1)
        del self.entry["has_subtitle_metadata"]
        self.fails("字幕状态未知", 1)

    def test_download_failed(self):
        self.fault = "download"
        self.fails("下载", 2)

    def test_audio_probe_failed(self):
        self.probe = b"private"
        self.fails("音频", 2)

    def test_cloud_http_redacted_and_no_retry(self):
        self.fault = "asr"
        self.result.update(
            qa={"status": "fail"},
            chunks=[{"status": "failed", "error": "ASR HTTP 429: private HTTP 403"}],
        )
        self.fails("云转写.*HTTP 429", 3)

    def test_qa_warn(self):
        self.fails("转写 QA.*warn", 3)

    def test_qa_fail_on_nonzero_exit(self):
        self.result["qa"]["status"] = "fail"
        self.fault = "asr"
        self.fails("转写 QA.*fail", 3)

    def test_nonzero_exit_never_accepts_pass(self):
        self.result["qa"]["status"] = "pass"
        self.fault = "asr"
        with patch.object(s, "asr_text", return_value="fake"):
            self.fails("云转写退出异常", 3)

    def test_malformed_transcript(self):
        self.result = {"qa": "private"}
        self.fails("转写 QA", 3)

    def do_probe(self, key, limit=4):
        import probe

        path = self.root / "selected.json"
        path.write_text(json.dumps([{"item_id": self.key}]))
        lib = self.root / "lib"
        lib.mkdir()
        db = s.wiki.load(lib)
        _, ids = s.wiki.ingest(db, path)
        token = s.wiki.register(db, ids)
        s.wiki.save(lib, db, {})
        before = (lib / "wiki.json").read_bytes()
        argv = [
            "probe",
            "--wiki",
            str(lib),
            "--batch",
            token,
            "--id",
            key,
            "--transcribe",
            str(self.args.transcribe),
            "--profile",
            "Default",
            "--max-seconds",
            str(limit),
        ]
        with patch.object(sys, "argv", argv), patch.object(
            s.subprocess, "run", side_effect=self.fake
        ), patch.object(s.subprocess, "check_output", return_value=self.probe), patch.object(
            s.shutil, "which", return_value="fixture"
        ), patch.dict(
            os.environ, {}, clear=True
        ):
            try:
                probe.main()
            finally:
                self.assertFalse((lib / "speech-attempts").exists())
                self.assertEqual(before, (lib / "wiki.json").read_bytes())

    def test_probe_only_reads_one_no_cloud(self):
        self.do_probe(self.key)
        self.assertEqual(self.calls, ["collect", "download"])

    def test_probe_denies_unselected_before_collection(self):
        with self.assertRaisesRegex(s.Problem, "批次"):
            self.do_probe("7123456789012345679")
        self.assertEqual(self.calls, [])

    def test_probe_stops_before_download_on_duration_limit(self):
        with self.assertRaisesRegex(s.Problem, "授权时长"):
            self.do_probe(self.key, limit=2)
        self.assertEqual(self.calls, ["collect"])
