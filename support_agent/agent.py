"""Orchestrate retrieval, reranking, scoring, routing, and response generation.

Routing lives in policy.decide. Post-generation checks reject empty answers.
"""

from __future__ import annotations

from .cache import AnswerCache, CachedAnswer, evidence_digest
from .classification import Classification, Classifier, RuleClassifier, cache_source, normalize
from .config import DEFAULT_SETTINGS, Settings
from .domain import Action, Decision, Inquiry
from .llm import Answerer
from .memory import InMemoryStateStore, StateStore
from .observability import NullObserver, Observer, new_trace_id
from .policy import PolicyInput, after_generation, decide
from .retrieval import RetrievalBackend, compute_reranked, retrieval_confidence


class SupportAgent:
    def __init__(
        self,
        retrieval: RetrievalBackend,
        answerer: Answerer,
        reranker=None,
        store: StateStore | None = None,
        settings: Settings = DEFAULT_SETTINGS,
        observer: Observer | None = None,
        classifier: Classifier | None = None,
        cache: AnswerCache | None = None,
        cache_version: tuple[str, str] | None = None,
    ) -> None:
        self.retrieval = retrieval
        self.answerer = answerer
        self.reranker = reranker  # Optional object implementing rerank(question, docs).
        self.store = store or InMemoryStateStore()
        self.settings = settings
        self.observer = observer or NullObserver()
        self.classifier = classifier or RuleClassifier()
        self.cache = cache
        # Knowledge + generation/policy revision; change or clear on rollout.
        self.cache_version = cache_version

    def handle(self, inq: Inquiry) -> Decision:
        trace = new_trace_id()
        from copy import deepcopy

        try:
            state = deepcopy(self.store.get(inq.conversation_id))
        except Exception:
            return self._review(trace, "state_read_failed")
        query = inq.text.strip()
        if not query or not inq.conversation_id.strip():
            return self._review(trace, "missing_input")
        if state.clarify_pending and len(state.history) >= 2:
            question, prompt = state.history[-2:]
            if (question[0], prompt[0]) == ("user", "assistant"):
                query = "\n".join([question[1], query])
        from .hybrid import language_of

        language = (
            inq.language or state.language or getattr(self.retrieval, "detect", language_of)(query)
        )
        if language:
            language = language.lower().split("-")[0]
        state.language = language
        try:
            result = self._route(inq, trace, state, query, language)
        except Exception:
            return self._review(trace, "pipeline_failed")
        state.clarify_pending = result.action is Action.CLARIFY
        reply = result.answer or result.clarifying_question
        if reply:
            state.history.extend([("user", inq.text), ("assistant", reply)])
            state.history = state.history[-2 * self.settings.max_history_turns :]
        try:
            self.store.save(inq.conversation_id, state)
        except Exception:
            return self._review(trace, "state_write_failed")
        self.observer.emit("decision", trace=trace, action=result.action.value)
        return result

    def _review(self, trace, reason):
        self.observer.emit("decision", trace=trace, action="escalate", reason=reason)
        return Decision(Action.ESCALATE, reason, 0.0, needs_review=True)

    def _route(self, inq, trace, state, query, language):
        classification = self.classifier.classify(query, language)
        if not isinstance(classification, Classification):
            raise ValueError("invalid classifier contract")
        self.observer.emit(
            "classification",
            trace=trace,
            topic=classification.topic,
            subtopic=classification.subtopic,
            confidence=classification.confidence,
        )
        if classification.requires_review:
            return self._review(trace, "classifier_requires_review")

        if hasattr(self.retrieval, "retrieve"):
            docs, expanded = self.retrieval.retrieve(
                query, language, self.settings.max_context_docs
            )
            self.observer.emit("search", trace=trace, expanded=expanded, hits=len(docs))
        else:
            docs = self.retrieval.search(query, top_k=self.settings.max_context_docs)

        reranked = self.reranker is not None
        if reranked and docs:
            docs = self.reranker.rerank(query, docs)
            docs = compute_reranked(docs)

        retrieval_conf, kept, note = retrieval_confidence(docs, reranked, self.settings)

        confidence = self.settings.blended_confidence(retrieval_conf, inq.intent_confidence)

        self.observer.emit(
            "retrieval",
            trace=trace,
            docs=len(docs),
            kept=len(kept),
            retrieval_confidence=retrieval_conf,
            reranked=reranked,
            note=note,
            candidates=[
                {"id": d.id, "score": d.rerank_score, "language": d.metadata.get("language")}
                for d in docs[:5]
            ],
        )

        intent = self.retrieval.assess(query, docs) if hasattr(self.retrieval, "assess") else None
        if intent == "review" or not inq.answerable:
            return Decision(Action.ESCALATE, "manual_review", confidence, needs_review=True)
        pin = PolicyInput(
            has_documents=bool(kept),
            confidence=confidence,
            off_topic=inq.off_topic,
            answerable=inq.answerable,
            needs_clarification=inq.needs_clarification or intent == "clarify",
            clarify_pending=state.clarify_pending,
        )
        topic = classification.topic if inq.topic == "general" else inq.topic
        pr = decide(pin, self.settings.thresholds_for(topic))
        self.observer.emit(
            "policy", trace=trace, action=pr.action.value, reason=pr.reason, confidence=confidence
        )

        sources = [d.id for d in kept[:3]]

        if pr.action is Action.CLARIFY:
            q = self.answerer.clarify(query, language, pr.reason)
            if not isinstance(q, str) or not q.strip():
                return Decision(
                    Action.ESCALATE, "empty_clarification", confidence, needs_review=True
                )
            return Decision(
                Action.CLARIFY,
                pr.reason,
                confidence,
                clarifying_question=q,
                sources=sources,
                clarify_pending_after=True,
            )
        if pr.action is Action.ESCALATE:
            return Decision(
                Action.ESCALATE, pr.reason, confidence, sources=sources, needs_review=True
            )
        key = self._cache_key(inq, state, query, language, classification, kept)
        cached = None
        if key is not None:
            try:
                cached = self.cache.get(key)
            except Exception:
                self.observer.emit("cache", trace=trace, status="read_error")
                key = None
        if cached is not None:
            self.observer.emit("cache", trace=trace, status="hit")
            return Decision(
                Action.ANSWER,
                pr.reason,
                confidence,
                answer=cached.text,
                sources=list(cached.sources),
                cache_status="hit",
            )
        self.observer.emit("cache", trace=trace, status="miss" if key else "bypass")
        answer = self.answerer.answer(query, kept, language)
        ok, why = after_generation(True, answer, self.settings.min_answer_chars)
        if not ok:
            return Decision(Action.ESCALATE, why, confidence, sources=sources, needs_review=True)
        cited = getattr(self.answerer, "last_source_ids", None)
        answer_sources = (
            cited
            if cited
            else ([kept[0].id] if getattr(self.answerer, "extractive", False) else sources)
        )
        status = "bypass"
        # Only grounded extractive FAQ responses enter this reference cache.
        expected = cache_source(query)
        if key is not None and answer_sources == [expected]:
            try:
                self.cache.put(key, CachedAnswer(answer, tuple(answer_sources)))
                status = "stored"
            except Exception:
                self.observer.emit("cache", trace=trace, status="write_error")
        return Decision(
            Action.ANSWER,
            pr.reason,
            confidence,
            answer=answer,
            sources=answer_sources,
            cache_status=status,
        )

    def _cache_key(self, inq, state, query, language, classification, kept):
        scope = inq.cache_scope
        version = self.cache_version
        expected = cache_source(query)
        if (
            self.cache is None
            or not isinstance(scope, tuple)
            or len(scope) != 3
            or not all(isinstance(s, str) and s.strip() for s in scope)
            or not isinstance(version, tuple)
            or len(version) != 2
            or not all(isinstance(v, str) and v.strip() for v in version)
            or not classification.cacheable
            or classification.confidence < 0.95
            or classification.requires_review
            or expected is None
            or state.clarify_pending
            or inq.needs_clarification
            or inq.off_topic
            or not inq.answerable
            or not getattr(self.answerer, "extractive", False)
            or len(kept) != 1
            or kept[0].id != expected
            or not language
        ):
            return None
        return (
            *scope,
            *version,
            language,
            classification.topic,
            classification.subtopic,
            normalize(query),
            evidence_digest(kept),
        )
