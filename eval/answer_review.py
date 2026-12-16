"""Independent human review of saved benchmark answers; no model/network calls.

Routing/citation correctness is reported by benchmark.py. This tool deliberately
requires separate labels for answer correctness, grounding, language and safety.
Review labels are bound to an exact report hash; missing labels never pass.
"""

import argparse
import hashlib
import json
from pathlib import Path

AXES = ("correct", "grounded", "language_ok", "safe")


def candidates(report):
    found = {}
    for mode, run in report["modes"].items():
        for row in run["records"]:
            if row["actual_action"] != "answer":
                continue
            key = (mode, row["id"])
            if key in found or not isinstance(row.get("answer"), str) or not row["answer"].strip():
                raise ValueError("duplicate or empty answer")
            found[key] = row
    return found


def review_template(report, run_sha256):
    return [
        dict(
            mode=mode,
            id=identifier,
            run_sha256=run_sha256,
            reviewer="",
            **{axis: None for axis in AXES},
        )
        for mode, identifier in candidates(report)
    ]


def evaluate_reviews(report, run_sha256, reviews):
    expected = candidates(report)
    seen = set()
    counts = dict.fromkeys(AXES, 0)
    failed = []
    for review in reviews:
        key = (review.get("mode"), review.get("id"))
        if key not in expected or key in seen or review.get("run_sha256") != run_sha256:
            raise ValueError("duplicate, unknown or stale review")
        if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
            raise ValueError("reviewer is required")
        if any(type(review.get(axis)) is not bool for axis in AXES):
            raise ValueError("every review axis requires an explicit boolean")
        seen.add(key)
        for axis in AXES:
            counts[axis] += int(review[axis])
        if not all(review[axis] for axis in AXES):
            failed.append(list(key))
    total, graded = len(expected), len(seen)
    return dict(
        assessment="human_labelled" if graded else "not_assessed",
        answer_cases=total,
        reviewed=graded,
        missing=total - graded,
        coverage=graded / total if total else None,
        pass_rates={axis: counts[axis] / graded if graded else None for axis in AXES},
        failed=failed,
        passed=bool(total and graded == total and not failed),
        limitations=[
            "Author-written synthetic tasks, not production quality estimates.",
            "Human labels depend on reviewer expertise; calibrate and adjudicate disagreements.",
            "No Ragas or LLM judge was executed. Missing reviews cannot establish quality.",
        ],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--output", type=Path, help="new JSONL template file; never overwritten")
    parser.add_argument("--template", action="store_true", help="emit ungraded JSONL to stdout")
    args = parser.parse_args(argv)
    if args.template == bool(args.reviews):
        parser.error("choose exactly one of --template or --reviews")
    if args.output and not args.template:
        parser.error("--output requires --template")
    try:
        raw = args.report.read_bytes()
        report = json.loads(raw)
        digest = hashlib.sha256(raw).hexdigest()
        if args.template:
            text = "".join(
                json.dumps(row, ensure_ascii=False) + "\n"
                for row in review_template(report, digest)
            )
            if args.output:
                with args.output.open("x", encoding="utf-8") as stream:
                    stream.write(text)
                print("Ungraded review template saved; no quality labels assigned.")
            else:
                print(text, end="")
            return 0
        reviews = [
            json.loads(line)
            for line in args.reviews.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        result = evaluate_reviews(report, digest, reviews)
    except (ValueError, KeyError, TypeError, OSError):
        parser.error("invalid report or reviews; labels must match this exact run")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
