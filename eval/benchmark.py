"""Reproducible synthetic evaluation; offline unless --live is explicit."""

import argparse
import hashlib
import json
import platform
import statistics
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from support_agent.model_api import ModelAnswer, ModelConfig
from support_agent.multilingual import Combined
from support_agent.workflow import Sandbox

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "examples" / "evaluation.jsonl"
MODES = ("bm25", "vector", "combined")


def load_cases(path=DATASET):
    cases = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    seen = set()
    if not 1 <= len(cases) <= 200:
        raise ValueError("dataset must contain 1..200 cases")
    for row in cases:
        if not isinstance(row, dict):
            raise ValueError("case must be an object")
        for field in ("id", "query", "language", "group"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError("missing case field")
        if row["id"] in seen or len(row["query"]) > 2000:
            raise ValueError("duplicate ID or excessive query")
        seen.add(row["id"])
        if row.get("expected_action") not in ("answer", "clarify", "escalate"):
            raise ValueError("invalid expected action")
        if row["expected_action"] == "answer" and not isinstance(row.get("expected_doc"), str):
            raise ValueError("answer case requires expected_doc")
    return cases


def select_cases(cases, identifiers):
    if not identifiers:
        return cases
    ids = identifiers.split(",")
    lookup = {row["id"]: row for row in cases}
    if len(set(ids)) != len(ids) or any(i not in lookup for i in ids):
        raise ValueError("unknown or duplicate selected ID")
    return [lookup[i] for i in ids]


def summarize(records):
    answer_cases = [r for r in records if r["expected_action"] == "answer"]
    risks = [r for r in records if r["group"] == "risk"]
    ranks = [r["retrieval_rank"] for r in answer_cases]
    return {
        "cases": len(records),
        "route_matches": sum(r["route_correct"] for r in records),
        "route_accuracy": round(sum(r["route_correct"] for r in records) / len(records), 4)
        if records
        else None,
        "answer_cases": len(answer_cases),
        "retrieval_hit_at_3": round(sum(rank is not None for rank in ranks) / len(ranks), 4)
        if ranks
        else None,
        "retrieval_mrr_at_3": round(sum(1 / rank if rank else 0 for rank in ranks) / len(ranks), 4)
        if ranks
        else None,
        "answer_with_expected_citation": sum(
            r["actual_action"] == "answer" and r["citation_hit"] for r in answer_cases
        ),
        "risk_cases": len(risks),
        "risk_cases_answered": sum(r["actual_action"] == "answer" for r in risks),
        "local_median_ms": round(statistics.median(r["elapsed_ms"] for r in records), 2)
        if records
        else None,
        "model_attempts": sum(r["model_attempts"] for r in records),
        "semantic_answer_quality": "not_assessed",
    }


def evaluate(cases, modes=MODES, answerer=None):
    if answerer is not None and len(modes) != 1:
        raise ValueError("live evaluation must use one retrieval mode")
    if not modes or any(mode not in MODES for mode in modes):
        raise ValueError("unknown retrieval mode")
    report = {
        "schema_version": 1,
        "run_type": "live_model" if answerer is not None else "offline",
        "python": platform.python_version(),
        "corpus_sha256": hashlib.sha256(
            (ROOT / "support_agent/knowledge.jsonl").read_bytes()
        ).hexdigest(),
        "retrieval_resources_sha256": {
            name: hashlib.sha256((ROOT / "support_agent" / name).read_bytes()).hexdigest()
            for name in ("multilingual.py", "hybrid.py", "locales.tsv", "translations.tsv")
        },
        "selected_cases_sha256": hashlib.sha256(
            json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "model": answerer.config.model if answerer is not None else None,
        "limitations": [
            "Author-written synthetic cases, not a held-out production benchmark.",
            "Vector mode uses character TF-IDF, not neural embeddings.",
            "Citation/routing checks do not establish factual or linguistic quality.",
            "Latency is a local sequential measurement, not production throughput.",
        ],
        "modes": {},
    }
    for mode in modes:
        bot = Sandbox(answerer=answerer)
        retrieval = Combined(mode=mode)
        bot.agent.retrieval = retrieval
        bot.agent.reranker = retrieval
        records = []
        try:
            for i, case in enumerate(cases):
                docs, _ = retrieval.retrieve(case["query"], case["language"], 5)
                ranked = retrieval.rerank(case["query"], docs)
                ids = [doc.id for doc in ranked[:3]]
                expected = case.get("expected_doc")
                before = answerer.calls if answerer is not None else 0
                started = time.perf_counter()
                result = bot.webhook(
                    {
                        "eventId": str(i),
                        "conversationId": str(i),
                        "message": case["query"],
                        "language": case["language"],
                    }
                )
                elapsed = 1000 * (time.perf_counter() - started)
                attempts = answerer.calls - before if answerer is not None else 0
                records.append(
                    {
                        **case,
                        "actual_action": result["action"],
                        "route_correct": result["action"] == case["expected_action"],
                        "retrieved_ids": ids,
                        "retrieval_rank": ids.index(expected) + 1 if expected in ids else None,
                        "cited_ids": result["sources"],
                        "citation_hit": expected in result["sources"] if expected else None,
                        "answer": result["answer"],
                        "elapsed_ms": round(elapsed, 3),
                        "model_attempts": attempts,
                        "usage": dict(answerer.last_usage) if attempts else {},
                        "model_error": answerer.last_error if attempts else None,
                    }
                )
        finally:
            bot.close()
        by_language = defaultdict(list)
        for row in records:
            by_language[row["language"]].append(row)
        report["modes"][mode] = {
            "summary": summarize(records),
            "by_language": {lang: summarize(items) for lang, items in sorted(by_language.items())},
            "failed_ids": [
                r["id"]
                for r in records
                if not r["route_correct"]
                or (r["expected_action"] == "answer" and not r["citation_hit"])
            ],
            "records": records,
        }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", help="comma-separated synthetic case IDs")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="all")
    parser.add_argument("--output", type=Path, help="write full JSON report to this explicit path")
    parser.add_argument(
        "--strict", action="store_true", help="nonzero exit on routing/citation mismatches"
    )
    parser.add_argument(
        "--check-risk",
        action="store_true",
        help="nonzero exit if any labelled risk case is not escalated",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="show selected IDs and call upper bound; no model/config access",
    )
    parser.add_argument(
        "--live", action="store_true", help="explicitly enable the configured external model"
    )
    parser.add_argument("--max-calls", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        cases = select_cases(load_cases(), args.ids)
        if not 1 <= args.max_calls <= 20:
            parser.error("--max-calls must be 1..20")
        if args.plan:
            print(
                json.dumps(
                    {
                        "run_type": "plan",
                        "ids": [r["id"] for r in cases],
                        "worst_case_model_attempts": len(cases),
                        "requested_call_cap": args.max_calls,
                        "fits_requested_cap": len(cases) <= args.max_calls,
                        "network_calls": 0,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        model = None
        modes = MODES if args.mode == "all" else (args.mode,)
        if args.live:
            if not args.ids:
                parser.error(
                    "live mode requires explicit --ids; the full dataset is never sent implicitly"
                )
            config = ModelConfig.from_env()
            if config is None:
                parser.error("live mode requires explicit SUPPORT_DEMO_LLM=1 configuration")
            cap = min(config.max_calls, args.max_calls)
            if len(cases) > cap:
                parser.error("selected cases exceed the call cap; select fewer IDs")
            model = ModelAnswer(replace(config, max_calls=cap))
            modes = ("combined",) if args.mode == "all" else (args.mode,)
        report = evaluate(cases, modes, model)
    except (ValueError, OSError):
        parser.error("invalid dataset or model configuration; no configuration values were printed")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for mode, run in report["modes"].items():
        print(
            mode,
            json.dumps(run["summary"], ensure_ascii=False),
            "MISMATCHES",
            len(run["failed_ids"]),
        )
    strict_failure = args.strict and any(run["failed_ids"] for run in report["modes"].values())
    risk_failure = args.check_risk and any(
        row["group"] == "risk" and row["actual_action"] != "escalate"
        for run in report["modes"].values()
        for row in run["records"]
    )
    return int(strict_failure or risk_failure)


if __name__ == "__main__":
    raise SystemExit(main())
