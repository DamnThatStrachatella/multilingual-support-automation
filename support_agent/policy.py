"""Answer, clarify, or escalate using a single routing policy.

Thresholds are shared across runtime and tests. Terminal decisions clear the
clarification flag; missing evidence and invalid generated answers escalate.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, Thresholds
from .domain import Action


@dataclass(frozen=True)
class PolicyInput:
    has_documents: bool
    confidence: float
    off_topic: bool = False
    answerable: bool = True
    needs_clarification: bool = False
    clarify_pending: bool = False


@dataclass(frozen=True)
class PolicyResult:
    action: Action
    reason: str
    set_clarify_pending: bool


def decide(inp: PolicyInput, thresholds: Thresholds) -> PolicyResult:
    """Route an inquiry without side effects."""

    if not inp.has_documents or (inp.off_topic and not inp.answerable):
        return PolicyResult(Action.ESCALATE, "нет документов или вопрос вне темы", False)

    c = inp.confidence

    if c <= thresholds.escalate:
        return PolicyResult(
            Action.ESCALATE, f"низкая уверенность {c:.2f} <= {thresholds.escalate}", False
        )

    if (thresholds.escalate < c < thresholds.clarify) or inp.needs_clarification:
        if inp.clarify_pending:
            return PolicyResult(
                Action.ESCALATE, "после уточнения уверенность всё ещё низкая", False
            )
        return PolicyResult(Action.CLARIFY, f"нужно уточнение при уверенности {c:.2f}", True)

    if c >= thresholds.cache:
        return PolicyResult(Action.ANSWER, f"высокая уверенность {c:.2f}", False)

    return PolicyResult(Action.ESCALATE, f"нештатная уверенность {c:.2f}", False)


def after_generation(
    action_is_answer: bool, answer: str | None, min_chars: int
) -> tuple[bool, str]:
    """Validate generated text. Return (ok, reason); invalid answers must escalate."""
    if not action_is_answer:
        return True, ""
    if not answer or len(answer.strip()) < min_chars:
        return False, "сгенерированный ответ пуст или слишком короткий"
    return True, ""


def decide_from_settings(
    inp: PolicyInput, settings: Settings, topic: str = "general"
) -> PolicyResult:
    return decide(inp, settings.thresholds_for(topic))
