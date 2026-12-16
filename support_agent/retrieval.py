"""Retrieval and confidence scoring.

Use the top-three mean without reranking. Fall back to similarity when the top
reranker score is low; a missing reranker must not imply high confidence.
"""

from __future__ import annotations

from typing import Protocol

from .config import Settings
from .domain import RetrievedDoc


class RetrievalBackend(Protocol):
    def search(self, query: str, top_k: int) -> list[RetrievedDoc]: ...


def _tokens(text: str) -> set[str]:
    return {
        t for t in "".join(c.lower() if c.isalnum() else " " for c in text).split() if len(t) > 2
    }


class InMemoryBackend:
    """Deterministic word-overlap retrieval backend for tests."""

    def __init__(self, docs: list[RetrievedDoc]) -> None:
        self.docs = docs

    def search(self, query: str, top_k: int) -> list[RetrievedDoc]:
        q = _tokens(query)
        scored = []
        for d in self.docs:
            overlap = len(q & _tokens(d.content))
            sim = overlap / max(len(q), 1)
            scored.append(
                RetrievedDoc(
                    d.id,
                    d.content,
                    similarity=round(sim, 4),
                    rerank_score=d.rerank_score,
                    metadata=dict(d.metadata),
                )
            )
        scored.sort(key=lambda d: d.similarity or 0, reverse=True)
        return scored[:top_k]


def compute_reranked(docs: list[RetrievedDoc]) -> list[RetrievedDoc]:
    """Stably sort by rerank_score when available."""
    if not docs or docs[0].rerank_score is None:
        return docs
    return sorted(docs, key=lambda d: d.rerank_score or 0, reverse=True)


def retrieval_confidence(
    docs: list[RetrievedDoc], reranked: bool, settings: Settings
) -> tuple[float, list[RetrievedDoc], str]:
    """Return retrieval confidence, selected documents, and the scoring reason."""
    if not docs:
        return 0.0, [], "нет документов"

    if not reranked:
        top = docs[:3]
        sims = [d.similarity for d in top if d.similarity is not None]
        if not sims:
            # Missing scores must not imply high confidence.
            return 0.0, [], "нет оценок схожести"
        return round(min(max(sum(sims) / len(sims), 0.0), 1.0), 4), top, "среднее по топ-3"

    top = docs[0]
    top_score = top.rerank_score or 0.0
    if top_score < settings.rerank_abs_threshold:
        by_sim = [d for d in docs if (d.similarity or 0) >= 0.3][: settings.max_context_docs]
        if by_sim:
            avg = sum(d.similarity or 0 for d in by_sim) / len(by_sim)
            return round(min(max(avg, 0.0), 1.0), 4), by_sim, "низкий rerank — опора на схожесть"
        return round(top_score, 4), [], "нет релевантных документов"

    cutoff = top_score - settings.rerank_rel_gap
    kept = [d for d in docs if (d.rerank_score or 0) >= cutoff][: settings.max_context_docs]
    return round(top_score, 4), kept, "по rerank и относительному разрыву"
