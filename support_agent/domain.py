"""Domain types for inquiries, conversation state, and decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Action(str, Enum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    ESCALATE = "escalate"


@dataclass
class Inquiry:
    text: str
    conversation_id: str
    topic: str = "general"
    language: str | None = None
    # Optional external classifier signals.
    off_topic: bool = False
    answerable: bool = True
    needs_clarification: bool = False
    intent_confidence: float | None = None
    # Trusted integration context, never copied from unverified message fields.
    cache_scope: tuple[str, str, str] | None = None


@dataclass
class Decision:
    action: Action
    reason: str
    confidence: float
    clarifying_question: str | None = None
    answer: str | None = None
    sources: list[str] = field(default_factory=list)
    needs_review: bool = False
    clarify_pending_after: bool = False
    cache_status: str = "bypass"

    @property
    def is_terminal(self) -> bool:
        return self.action in (Action.ANSWER, Action.ESCALATE)


@dataclass
class RetrievedDoc:
    id: str
    content: str
    similarity: float | None = None
    rerank_score: float | None = None
    metadata: dict = field(default_factory=dict)
