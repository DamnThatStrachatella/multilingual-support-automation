"""Replaceable topic contract and a conservative offline reference classifier.

Scores are rule labels, not calibrated model probabilities. Classification never
provides authorization. Only exact, public FAQ queries can enable answer reuse.
"""

import math
import re
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Classification:
    topic: str = "unknown"
    subtopic: str = "unknown"
    confidence: float = 0.0
    cacheable: bool = False
    requires_review: bool = False

    def __post_init__(self):
        if not all(isinstance(s, str) and s.strip() for s in (self.topic, self.subtopic)):
            raise ValueError("classification labels must be nonempty strings")
        if type(self.cacheable) is not bool or type(self.requires_review) is not bool:
            raise ValueError("classification flags must be booleans")
        if not math.isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError("classification confidence must be finite and within [0,1]")


class Classifier(Protocol):
    def classify(self, text: str, language: str | None) -> Classification: ...


def normalize(text: str) -> str:
    """Keep punctuation/negation; no fuzzy equivalence for cached questions."""
    return " ".join(text.casefold().split())


# Small explicit bilingual fixture, not a production taxonomy or a learned model.
FAQS = {
    "download invoice": ("documents", "receipt", "receipt"),
    "где скачать квитанцию?": ("documents", "receipt", "receipt"),
    "forgot my password": ("account", "password_help", "password"),
    "поменять пароль": ("account", "password_help", "password"),
}
RISK = re.compile(
    r"refund|charged|fraud|ban(?:ned)?|unblock|restric|freeze|frozen|"
    r"верн|возврат|списал|фрод|блок|разбан|мороз|огранич",
    re.IGNORECASE,
)


class RuleClassifier:
    def classify(self, text: str, language: str | None) -> Classification:
        if RISK.search(text):
            return Classification("sensitive", "account_or_money", 1.0)
        rule = FAQS.get(normalize(text))
        if rule:
            return Classification(rule[0], rule[1], 1.0, cacheable=True)
        return Classification()


def cache_source(text: str) -> str | None:
    """Independent exact-query allowlist: custom classifiers cannot expand it."""
    rule = FAQS.get(normalize(text))
    return rule[2] if rule and not RISK.search(text) else None
