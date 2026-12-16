"""Centralized thresholds and environment variable names; no embedded credentials."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Thresholds:
    escalate: float = 0.50
    clarify: float = 0.70
    cache: float = 0.70

    def __post_init__(self) -> None:
        if not (self.escalate < self.clarify <= self.cache):
            raise ValueError("нужно escalate < clarify <= cache")


@dataclass
class Settings:
    # Default routing thresholds are defined here only.
    default_thresholds: Thresholds = field(default_factory=Thresholds)
    topic_thresholds: dict[str, Thresholds] = field(default_factory=dict)

    # Confidence blending.
    weight_retrieval: float = 0.7
    weight_intent: float = 0.3
    intent_default_confidence: float = 0.5

    # Retrieval filtering.
    rerank_abs_threshold: float = 0.01
    rerank_rel_gap: float = 0.25
    max_context_docs: int = 5

    # Generation.
    min_answer_chars: int = 10
    answer_temperature: float = 0.1

    # Conversation memory.
    history_ttl_seconds: int = 1800
    max_history_turns: int = 5

    # Credential variable names; adapters read values from the environment.
    env_openai_key: str = "OPENAI_API_KEY"
    env_supabase_url: str = "SUPABASE_URL"
    env_supabase_key: str = "SUPABASE_SERVICE_KEY"
    env_redis_url: str = "REDIS_URL"

    @classmethod
    def from_env(cls) -> Settings:
        s = cls()
        # Allow threshold overrides without embedding credentials.
        if v := os.environ.get("SA_ESCALATE"):
            t = Thresholds(float(v), s.default_thresholds.clarify, s.default_thresholds.cache)
            s.default_thresholds = t
        if v := os.environ.get("SA_CLARIFY"):
            t = s.default_thresholds
            s.default_thresholds = Thresholds(t.escalate, float(v), max(float(v), t.cache))
        return s

    def thresholds_for(self, topic: str) -> Thresholds:
        return self.topic_thresholds.get(topic, self.default_thresholds)

    def blended_confidence(
        self, retrieval_confidence: float, intent_confidence: float | None
    ) -> float:
        """Blend confidence scores, using the default when intent confidence is missing."""
        ic = self.intent_default_confidence if intent_confidence is None else intent_confidence
        total = self.weight_retrieval + self.weight_intent
        return round(
            (self.weight_retrieval * retrieval_confidence + self.weight_intent * ic) / total, 4
        )


DEFAULT_SETTINGS = Settings()
