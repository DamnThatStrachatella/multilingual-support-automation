"""Answering protocol and deterministic test implementation.

The optional provider adapter lives in model_api.py and reads credentials from the environment.
"""

from __future__ import annotations

from typing import Protocol

from .domain import RetrievedDoc


class Answerer(Protocol):
    def answer(self, question: str, contexts: list[RetrievedDoc], language: str | None) -> str: ...
    def clarify(self, question: str, language: str | None, reason: str = "") -> str: ...


class FakeAnswerer:
    """Predictable test answers, including empty and short responses."""

    def __init__(
        self,
        answer: str = "Инструкция: откройте раздел и нажмите кнопку.",
        clarify: str = "Уточните, пожалуйста, на каком шаге возникает проблема?",
    ) -> None:
        self._answer = answer
        self._clarify = clarify

    def answer(self, question: str, contexts: list[RetrievedDoc], language: str | None) -> str:
        return self._answer

    def clarify(self, question: str, language: str | None, reason: str = "") -> str:
        return self._clarify
