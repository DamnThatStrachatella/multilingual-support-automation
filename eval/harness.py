"""Policy regression checks against fixed synthetic cases.

Run: python -m eval.harness
Exits with 1 when action accuracy is below the required threshold.
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_agent import Inquiry, RetrievedDoc, Settings, SupportAgent  # noqa: E402
from support_agent.llm import FakeAnswerer  # noqa: E402
from support_agent.memory import ConversationState, InMemoryStateStore  # noqa: E402
from support_agent.observability import ListObserver  # noqa: E402

GOLDEN = pathlib.Path(__file__).parent / "golden.jsonl"
ACCURACY_GATE = 0.9


class FixedRetrieval:
    def __init__(self, docs: list[dict]) -> None:
        self.docs = docs

    def search(self, query: str, top_k: int) -> list[RetrievedDoc]:
        return [
            RetrievedDoc(
                d["id"], d.get("content", "x" * 40), similarity=d.get("similarity"), metadata={}
            )
            for d in self.docs
        ][:top_k]


def load_golden() -> list[dict]:
    return [
        json.loads(line) for line in GOLDEN.read_text(encoding="utf8").splitlines() if line.strip()
    ]


def run_case(case: dict, settings: Settings) -> tuple[str, str]:
    store = InMemoryStateStore()
    if case.get("clarify_pending"):
        store.save(case["id"], ConversationState(clarify_pending=True))
    answer = (
        ""
        if case.get("answer_mode") == "empty"
        else "Учебный ответ по инструкции, достаточно длинный."
    )
    agent = SupportAgent(
        retrieval=FixedRetrieval(case.get("docs", [])),
        answerer=FakeAnswerer(answer=answer),
        reranker=None,
        store=store,
        settings=settings,
        observer=ListObserver(),
    )
    inq = Inquiry(
        text=case["question"],
        conversation_id=case["id"],
        topic=case.get("topic", "general"),
        off_topic=case.get("off_topic", False),
        answerable=case.get("answerable", True),
        needs_clarification=case.get("needs_clarification", False),
        intent_confidence=case.get("intent_confidence"),
    )
    decision = agent.handle(inq)
    return decision.action.value, case["expected_action"]


def main() -> int:
    settings = Settings()
    rows = load_golden()
    ok = 0
    print(f"{'id':<22}{'expected':<12}{'actual':<12}result")
    for c in rows:
        got, exp = run_case(c, settings)
        good = got == exp
        ok += good
        print(f"{c['id']:<22}{exp:<12}{got:<12}{'OK' if good else 'FAIL'}")
    acc = ok / len(rows) if rows else 0.0
    print(f"\naction accuracy: {ok}/{len(rows)} = {acc:.0%}")
    if acc < ACCURACY_GATE:
        print(f"THRESHOLD FAILED: requires >= {ACCURACY_GATE:.0%}")
        return 1
    print("threshold passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
