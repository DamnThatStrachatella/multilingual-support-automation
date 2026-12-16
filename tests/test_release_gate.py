import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "release_gate", Path(__file__).resolve().parents[1] / "tools/release_gate.py"
)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "checks.json"
        self.stages = [
            {"name": name, "command": [sys.executable, "-c", "pass"]}
            for name in sorted(GATE.REQUIRED)
        ]

    def save(self):
        self.config.write_text(json.dumps({"version": 1, "stages": self.stages}), encoding="utf-8")

    def test_all_stages_required_and_unique(self):
        self.stages.pop()
        self.save()
        with self.assertRaises(ValueError):
            GATE.load_config(self.config)

    def test_duplicate_cannot_replace_required_stage(self):
        self.stages[-1] = self.stages[0]
        self.save()
        with self.assertRaises(ValueError):
            GATE.load_config(self.config)

    def test_shell_string_and_boolean_timeout_rejected(self):
        for field, value in (("command", "echo passed"), ("timeout_seconds", True)):
            with self.subTest(field=field):
                self.stages[0][field] = value
                self.save()
                with self.assertRaises(ValueError):
                    GATE.load_config(self.config)
                self.stages[0] = {
                    "name": self.stages[0]["name"],
                    "command": [sys.executable, "-c", "pass"],
                }

    def test_non_object_config_rejected(self):
        self.config.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            GATE.load_config(self.config)

    def test_logs_and_each_stage_survive_failure(self):
        self.stages[0]["command"] = [
            sys.executable,
            "-c",
            "print('failure evidence');raise SystemExit(7)",
        ]
        self.save()
        report = GATE.verify(self.root, self.config, self.root / "run")
        self.assertFalse(report["passed"])
        self.assertEqual(len(report["stages"]), 5)
        self.assertEqual(report["stages"][0]["exit"], 7)
        self.assertIn(
            "failure evidence", (self.root / "run" / report["stages"][0]["log"]).read_text()
        )

    def test_environment_credentials_not_forwarded(self):
        self.stages[0]["command"] = [
            sys.executable,
            "-c",
            "import os;assert 'OPENAI_API_KEY' not in os.environ;assert os.environ['SUPPORT_DEMO_LLM']=='0'",
        ]
        self.save()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-canary"}):
            self.assertTrue(GATE.verify(self.root, self.config, self.root / "run")["passed"])

    def test_python_uses_the_gate_interpreter_not_ambient_path(self):
        stage = {
            "name": "tests",
            "command": [
                "python",
                "-c",
                "import sys;assert sys.executable==sys.argv[1]",
                sys.executable,
            ],
        }
        self.assertTrue(GATE.run_stage(stage, self.root, self.root)["passed"])

    def test_unhashable_stage_name_and_boolean_version_rejected(self):
        self.stages[0]["name"] = []
        self.save()
        with self.assertRaises(ValueError):
            GATE.load_config(self.config)
        self.config.write_text('{"version": true, "stages": []}', encoding="utf-8")
        with self.assertRaises(ValueError):
            GATE.load_config(self.config)

    def test_cleanup_failure_blocks_remaining_commands(self):
        self.save()
        failed = {"name": "first", "exit": None, "passed": False, "error": "cleanup_failed"}
        with patch.object(GATE, "run_stage", return_value=failed) as run:
            report = GATE.verify(self.root, self.config, self.root / "run")
        self.assertEqual(run.call_count, 1)
        self.assertFalse(report["passed"])
        self.assertTrue(
            all(s["error"] == "skipped_after_cleanup_failure" for s in report["stages"][1:])
        )

    def test_stop_failure_is_bounded_and_reported(self):
        from unittest.mock import Mock

        proc = Mock()
        proc.poll.return_value = None
        with (
            patch.object(GATE.os, "name", "nt"),
            patch.object(GATE.subprocess, "run", side_effect=OSError),
        ):
            self.assertFalse(GATE.stop_tree(proc))
        proc.poll.return_value = 0
        with (
            patch.object(GATE.os, "name", "nt"),
            patch.object(GATE.subprocess, "run", side_effect=OSError),
        ):
            self.assertTrue(GATE.stop_tree(proc))

    def test_stale_report_is_not_reused(self):
        self.save()
        output = self.root / "run"
        output.mkdir()
        with self.assertRaises(ValueError):
            GATE.verify(self.root, self.config, output)

    def test_timeout_and_missing_executable_fail(self):
        for stage in (
            {
                "name": "load",
                "command": [sys.executable, "-c", "import time;time.sleep(5)"],
                "timeout_seconds": 1,
            },
            {"name": "tests", "command": ["definitely-not-installed-tool-xyz"]},
        ):
            result = GATE.run_stage(stage, self.root, self.root)
            self.assertFalse(result["passed"])
            self.assertIn(result["error"], ("timeout", "launch_failed"))
