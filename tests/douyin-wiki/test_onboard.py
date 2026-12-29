"""First-run conversation and redacted checks with a private HOME, no live CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(
    os.environ.get("SKILL_DIR", Path(__file__).resolve().parents[2] / "skills/douyin-wiki")
)
sys.path.insert(0, str(SKILL / "scripts"))
import onboard
import wiki


class Onboard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.lib = self.home / "笔记 仓库" / "抖音知识库"
        self.config = self.home / "private" / "opts.json"
        self.env = {"HOME": str(self.home), "PATH": str(self.home), "PYTHONUTF8": "1"}

    def run_setup(self, *args, fail=False):
        r = subprocess.run(
            [sys.executable, "-IBS", SKILL / "scripts/onboard.py", "--config", self.config, *args],
            cwd=self.home,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(bool(r.returncode), fail, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        if fail:
            return r.stderr
        return json.loads(r.stdout)

    def fake_cli(self, **override):
        data = dict(logged_in=True, open_id="private-id", access_token="private-value")
        data.update(override)
        self.client = self.home / "douyin-open-cli"
        self.client.write_text(
            "#!" + sys.executable + "\nimport json,sys\n"
            "assert sys.argv[1:]==['auth','status']\n"
            "print(" + repr(json.dumps(dict(ok=True, data=data))) + ")\n",
            encoding="utf8",
        )
        self.client.chmod(0o700)

    def test_resumes_offline_without_login_and_does_not_touch_user_notes(self):
        self.assertEqual(self.run_setup()["step"], "wiki")
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run_setup("--wiki", self.lib)["step"], "mode")
        self.assertEqual(self.run_setup("--mode", "offline")["step"], "speech")
        self.assertEqual(self.run_setup("--speech", "none")["step"], "init")
        self.assertFalse(self.lib.exists())
        self.assertEqual(self.run_setup("--init")["step"], "ready")
        self.assertEqual(self.config.stat().st_mode & 0o077, 0)
        self.assertEqual(self.run_setup()["settings"]["wiki"], str(self.lib))
        self.assertTrue((self.lib / "wiki.json").is_file())
        note = self.lib / "我的笔记.md"
        note.write_text("保留")
        self.run_setup("--init")
        self.assertEqual(note.read_text(), "保留")

    def test_cli_missing_login_scope_and_daily_preference(self):
        self.assertEqual(self.run_setup("--wiki", self.lib, "--mode", "cli")["step"], "cli")
        self.fake_cli(open_id="", logged_in=False)
        self.assertEqual(self.run_setup()["step"], "login")
        self.fake_cli(missing_scopes=["user.video.engagement.records"])
        self.assertEqual(self.run_setup()["step"], "login")
        self.fake_cli(logged_in=False, credential_status="expired")
        self.assertEqual(self.run_setup("--speech", "none")["step"], "count")
        self.assertEqual(self.run_setup("--count", "50")["step"], "schedule")
        self.assertEqual(self.run_setup("--schedule", "daily")["step"], "timezone")
        self.assertEqual(self.run_setup("--timezone", "UTC")["step"], "time")
        state = self.run_setup("--time", "08:15", "--init")
        self.assertEqual(state["step"], "ready")
        self.assertIn("50", state["first_argv"])
        self.assertNotIn("--bind-account", state["first_argv"])
        self.assertFalse(state["bound"])
        self.assertNotIn("daily_argv", state)
        self.assertFalse(state["scheduled"])
        self.assertNotIn("private-id", str(state) + self.config.read_text())
        self.assertNotIn("private-value", str(state) + self.config.read_text())
        self.assertNotIn("account", wiki.load(self.lib))
        self.assertEqual(self.run_setup("--date", "2026-12-10")["step"], "init")
        state = self.run_setup("--init")
        self.assertIn("2026-12-10", state["first_argv"])
        self.assertNotIn("--date", state["update_argv"])
        self.assertNotIn("--date", self.run_setup("--latest", "--init")["first_argv"])

    def test_account_change_and_existing_library(self):
        self.fake_cli()
        self.run_setup(
            "--wiki",
            self.lib,
            "--mode",
            "cli",
            "--count",
            "10",
            "--speech",
            "none",
            "--schedule",
            "daily",
            "--timezone",
            "UTC",
            "--time",
            "08:00",
            "--init",
        )
        db = wiki.load(self.lib)
        db["account"] = dict(salt="s", fingerprint=wiki.sha("s|private-id"))
        wiki.save(self.lib, db, wiki.load(self.lib))
        self.assertIn("--yesterday", self.run_setup()["daily_argv"])
        self.fake_cli(open_id="another")
        self.assertEqual(self.run_setup()["step"], "account")

    def test_rejects_bad_params_foreign_dirs_and_demo(self):
        for bad in (
            ("--count", "0"),
            ("--count", "101"),
            ("--time", "24:00"),
            ("--timezone", "/tmp"),
            ("--profile", "../Default"),
            ("--date", "2026-02-30"),
            ("--wiki", "relative"),
        ):
            self.run_setup(*bad, fail=True)
        self.lib.mkdir(parents=True)
        (self.lib / "笔记.md").write_text("原件")
        self.run_setup("--wiki", self.lib, fail=True)
        self.assertFalse(self.config.exists())
        other = self.home / "demo"
        subprocess.run(
            [sys.executable, "-IBS", SKILL / "scripts/wiki.py", "--wiki", other, "demo"],
            env=self.env,
            check=True,
            capture_output=True,
        )
        self.run_setup("--wiki", other, fail=True)
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text('{"unrelated":"do not replace"}')
        self.run_setup("--wiki", self.home / "empty", fail=True)
        self.assertIn("unrelated", self.config.read_text())

    def test_browser_confirmation_bound_to_profile(self):
        (self.home / "config.json").write_text("{}")
        (self.home / "weights.npz").write_bytes(b"fixture")
        with patch.object(onboard, "local_missing", return_value=[]):
            p = dict(speech="local", profile="Default", model=str(self.home), max_seconds=420)
            self.assertEqual(onboard.speech_step(p)["step"], "browser")
            p["browser_confirmed"] = True
            self.assertIsNone(onboard.speech_step(p))
        with patch.object(onboard, "local_missing", return_value=["ffmpeg"]):
            self.assertEqual(onboard.speech_step(p)["step"], "dependencies")

    def test_explicit_new_config_for_another_library(self):
        self.run_setup("--wiki", self.lib, "--mode", "offline", "--speech", "none", "--init")
        self.run_setup("--wiki", self.home / "other", fail=True)
        self.assertEqual(self.run_setup()["settings"]["wiki"], str(self.lib))

    def test_initial_binding_then_daily_with_one_saved_config(self):
        client = self.home / "douyin-open-cli"
        client.write_text(
            "#!"
            + sys.executable
            + "\n"
            + """
import json,sys
if sys.argv[1:]==["auth","status"]:
    data=dict(logged_in=True,open_id="fixture-user")
else:
    assert sys.argv[1:3]==["user","favorites"]
    daily="--min-time" in sys.argv and "--max-time" in sys.argv
    key="70000000002" if daily else "70000000001"
    data=dict(err_no=0,data=dict(ItemIds=[key],Items=[],HasMore=False))
print(json.dumps(dict(ok=True,data=data)))
"""
        )
        client.chmod(0o700)
        settings = self.run_setup(
            "--wiki",
            self.lib,
            "--mode",
            "cli",
            "--speech",
            "none",
            "--schedule",
            "daily",
            "--count",
            "10",
            "--time",
            "09:00",
            "--timezone",
            "UTC",
            "--init",
        )

        def invoke(argv):
            result = subprocess.check_output(
                [sys.executable, "-IBS", *argv], env=self.env, cwd=SKILL, text=True
            )
            return json.loads(result.splitlines()[-1])

        first = invoke([*settings["first_argv"], "--bind-account"])
        self.assertEqual(first["ids"], ["70000000001"])
        again = self.run_setup()
        self.assertTrue(again["bound"])
        self.assertFalse(again["scheduled"])
        daily = invoke(again["daily_argv"])
        self.assertEqual(daily["ids"], ["70000000002"])
        before = (self.lib / "wiki.json").read_bytes()
        self.assertEqual(daily, invoke(again["daily_argv"]))
        self.assertEqual(before, (self.lib / "wiki.json").read_bytes())
        self.assertNotIn("fixture-user", self.config.read_text())
        self.assertIn("知识地图", (self.lib / "00-知识地图.md").read_text())
