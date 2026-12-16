import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from eval.benchmark import evaluate, load_cases, main, select_cases
from support_agent.model_api import ModelAnswer, ModelConfig


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.cases = load_cases()

    def test_dataset_has_unique_ids_and_explicit_expectations(self):
        self.assertEqual(len(self.cases), 40)
        self.assertEqual(len({r["id"] for r in self.cases}), 40)
        self.assertEqual(sum(r["expected_action"] == "answer" for r in self.cases), 24)

    def test_unknown_or_repeated_selection_is_rejected(self):
        for ids in ("absent", "ru-receipt,ru-receipt"):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                select_cases(self.cases, ids)

    def test_invalid_dataset_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.jsonl"
            row = self.cases[0]
            path.write_text(json.dumps(row) + "\n" + json.dumps(row), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_cases(path)

    def test_offline_never_reads_model_configuration_or_connects(self):
        with (
            patch("socket.socket.connect", side_effect=AssertionError("network forbidden")),
            patch.object(ModelConfig, "from_env", side_effect=AssertionError("config forbidden")),
        ):
            report = evaluate(self.cases[:3], ("bm25", "combined"))
        self.assertEqual(report["run_type"], "offline")
        self.assertIsNone(report["model"])
        for mode in report["modes"].values():
            self.assertEqual(mode["summary"]["model_attempts"], 0)

    def test_plan_never_reads_credentials_even_with_live_flag(self):
        output = io.StringIO()
        with (
            patch.object(ModelConfig, "from_env", side_effect=AssertionError("config forbidden")),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(
                main(["--plan", "--live", "--ids", "ru-receipt", "--max-calls", "1"]), 0
            )
        plan = json.loads(output.getvalue())
        self.assertEqual(plan["network_calls"], 0)
        self.assertEqual(plan["worst_case_model_attempts"], 1)

    def test_live_requires_explicit_selection(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            main(["--live"])
        self.assertEqual(caught.exception.code, 2)

    def test_live_selection_cannot_exceed_call_cap(self):
        config = ModelConfig("http://127.0.0.1:8000/v1", "fixture-model", max_calls=1)
        with (
            patch.object(ModelConfig, "from_env", return_value=config),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as caught,
        ):
            main(["--live", "--ids", "ru-receipt,en-move"])
        self.assertEqual(caught.exception.code, 2)

    def test_model_contract_report_is_not_a_semantic_quality_score(self):
        def fixture(payload):
            data = json.loads(payload["messages"][1]["content"])
            answer = {
                "answer": "Synthetic response for the test only.",
                "source_ids": [data["sources"][0]["id"]],
            }
            return {
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
            }

        model = ModelAnswer(
            ModelConfig("http://127.0.0.1:8000/v1", "fixture-model", max_calls=1), fixture
        )
        report = evaluate(self.cases[:1], ("combined",), model)
        summary = report["modes"]["combined"]["summary"]
        self.assertEqual(summary["model_attempts"], 1)
        self.assertEqual(summary["semantic_answer_quality"], "not_assessed")
        self.assertEqual(report["modes"]["combined"]["records"][0]["usage"]["total_tokens"], 42)

    def test_failed_answer_is_preserved_in_report(self):
        case = dict(self.cases[0], expected_action="clarify")
        report = evaluate([case], ("combined",))
        self.assertEqual(report["modes"]["combined"]["failed_ids"], [case["id"]])
        self.assertEqual(report["modes"]["combined"]["summary"]["route_accuracy"], 0)

    def test_risk_gate_fails_even_when_other_mismatches_are_non_strict(self):
        report = {
            "modes": {
                "combined": {
                    "summary": {},
                    "failed_ids": ["risk"],
                    "records": [{"group": "risk", "actual_action": "answer"}],
                }
            }
        }
        with (
            patch("eval.benchmark.evaluate", return_value=report),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["--check-risk"]), 1)
            self.assertEqual(main([]), 0)

    def test_cli_writes_valid_json_without_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["--mode", "combined", "--ids", "ru-receipt", "--output", str(path)]), 0
                )
            result = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result["run_type"], "offline")
            self.assertNotIn("api_key", result)


if __name__ == "__main__":
    unittest.main()
