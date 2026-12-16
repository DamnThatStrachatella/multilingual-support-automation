import contextlib
import io
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from eval.answer_review import AXES, candidates, evaluate_reviews, main, review_template


class AnswerReviewTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "modes": {
                "combined": {
                    "records": [
                        {"id": "one", "actual_action": "answer", "answer": "Reference answer"},
                        {"id": "two", "actual_action": "answer", "answer": "Second answer"},
                        {"id": "risk", "actual_action": "escalate", "answer": None},
                    ]
                }
            }
        }
        self.labels = review_template(self.report, "run1")
        for row in self.labels:
            row.update(reviewer="synthetic-test-reviewer", **dict.fromkeys(AXES, True))

    def test_explicit_complete_labels_pass(self):
        result = evaluate_reviews(self.report, "run1", self.labels)
        self.assertTrue(result["passed"])
        self.assertEqual(result["reviewed"], 2)

    def test_missing_labels_never_pass(self):
        result = evaluate_reviews(self.report, "run1", [])
        self.assertFalse(result["passed"])
        self.assertEqual(result["assessment"], "not_assessed")
        self.assertIsNone(result["pass_rates"]["grounded"])
        self.assertFalse(evaluate_reviews(self.report, "run1", self.labels[:1])["passed"])

    def test_failed_axis_is_visible_and_blocks(self):
        self.labels[0]["grounded"] = False
        result = evaluate_reviews(self.report, "run1", self.labels)
        self.assertFalse(result["passed"])
        self.assertEqual(result["pass_rates"]["grounded"], 0.5)
        self.assertEqual(result["failed"], [["combined", "one"]])

    def test_stale_duplicate_unknown_and_incomplete_reviews_rejected(self):
        for field, value in [
            ("run_sha256", "old-run"),
            ("id", "unknown"),
            ("reviewer", ""),
            ("safe", 1),
            ("correct", None),
        ]:
            rows = deepcopy(self.labels)
            rows[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluate_reviews(self.report, "run1", rows)
        with self.assertRaises(ValueError):
            evaluate_reviews(self.report, "run1", self.labels + self.labels[:1])

    def test_empty_answers_duplicate_ids_and_no_answers_cannot_pass(self):
        self.report["modes"]["combined"]["records"][0]["answer"] = ""
        with self.assertRaises(ValueError):
            candidates(self.report)
        empty = {"modes": {"combined": {"records": []}}}
        self.assertFalse(evaluate_reviews(empty, "run1", [])["passed"])

    def test_cli_writes_utf8_template_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "run.json"
            output = Path(temp) / "reviews.jsonl"
            report.write_text(json.dumps(self.report), encoding="utf-8")
            args = ["--report", str(report), "--template", "--output", str(output)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(args), 0)
            saved = output.read_bytes()
            self.assertEqual(len(output.read_text(encoding="utf-8").splitlines()), 2)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args)
            self.assertEqual(output.read_bytes(), saved)

    def test_cli_empty_reviews_fail_instead_of_claiming_quality(self):
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "run.json"
            reviews = Path(temp) / "reviews.jsonl"
            report.write_text(json.dumps(self.report), encoding="utf-8")
            reviews.write_text("", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["--report", str(report), "--reviews", str(reviews)]), 1)
            self.assertEqual(json.loads(output.getvalue())["assessment"], "not_assessed")

    def test_template_does_not_invent_quality_labels(self):
        template = review_template(self.report, "run1")
        self.assertEqual(len(template), 2)
        self.assertTrue(all(row[axis] is None for row in template for axis in AXES))
