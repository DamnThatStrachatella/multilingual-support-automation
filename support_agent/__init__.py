"""Support agent core.

Public entry points:
- Settings, DEFAULT_SETTINGS
- SupportAgent
- policy.decide, policy.after_generation
- retrieval.InMemoryBackend, retrieval_confidence
- llm.FakeAnswerer
"""

from .agent import SupportAgent
from .config import DEFAULT_SETTINGS, Settings, Thresholds
from .domain import Action, Decision, Inquiry, RetrievedDoc
from .memory import ConversationState, InMemoryStateStore
from .observability import JsonLineObserver, ListObserver, NullObserver

__all__ = [
    "DEFAULT_SETTINGS",
    "Action",
    "ConversationState",
    "Decision",
    "InMemoryStateStore",
    "Inquiry",
    "JsonLineObserver",
    "ListObserver",
    "NullObserver",
    "RetrievedDoc",
    "Settings",
    "SupportAgent",
    "Thresholds",
]
