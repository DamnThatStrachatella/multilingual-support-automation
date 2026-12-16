"""Conversation-state protocol and in-memory implementation for tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ConversationState:
    clarify_pending: bool = False
    language: str | None = None
    history: list[tuple[str, str]] = field(default_factory=list)  # (role, text)


class StateStore(Protocol):
    def get(self, conversation_id: str) -> ConversationState: ...
    def save(self, conversation_id: str, state: ConversationState) -> None: ...


class InMemoryStateStore:
    def __init__(self) -> None:
        self._data: dict[str, ConversationState] = {}

    def get(self, conversation_id: str) -> ConversationState:
        return self._data.setdefault(conversation_id, ConversationState())

    def save(self, conversation_id: str, state: ConversationState) -> None:
        self._data[conversation_id] = state

    def append_pair(
        self, conversation_id: str, question: str, answer: str, max_turns: int = 5
    ) -> None:
        st = self.get(conversation_id)
        st.history.append(("user", question))
        st.history.append(("assistant", answer))
        st.history = st.history[-(max_turns * 2) :]
        self.save(conversation_id, st)
