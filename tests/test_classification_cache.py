import math
import unittest
from dataclasses import replace

from support_agent.agent import SupportAgent
from support_agent.cache import AnswerCache, CachedAnswer
from support_agent.classification import Classification, RuleClassifier
from support_agent.domain import Action, Inquiry, RetrievedDoc
from support_agent.workflow import Sandbox


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Search:
    def __init__(self):
        self.docs = [RetrievedDoc("receipt", "Open Purchases and download the receipt.", 0.99)]
        self.calls = 0

    def search(self, query, top_k):
        self.calls += 1
        return self.docs[:top_k]


class Answer:
    extractive = True

    def __init__(self):
        self.calls = 0

    def answer(self, question, contexts, language):
        self.calls += 1
        return contexts[0].content


class FixedClassifier:
    def __init__(self, value):
        self.value = value

    def classify(self, text, language):
        return self.value


class ClassificationCacheTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.cache = AnswerCache(30, 2, self.clock)
        self.search = Search()
        self.answer = Answer()
        self.agent = SupportAgent(
            self.search, self.answer, cache=self.cache, cache_version=("kb1", "policy1")
        )
        self.inquiry = Inquiry(
            "Download invoice",
            "c",
            language="en",
            intent_confidence=0.99,
            cache_scope=("t1", "a1", "u1"),
        )

    def handle(self, **changes):
        return self.agent.handle(replace(self.inquiry, **changes))

    def test_exact_faq_hit_still_searches_and_preserves_sources(self):
        first = self.handle()
        second = self.handle()
        self.assertEqual((first.cache_status, second.cache_status), ("stored", "hit"))
        self.assertEqual(self.answer.calls, 1)
        self.assertEqual(self.search.calls, 2)
        self.assertEqual((first.answer, first.sources), (second.answer, second.sources))

    def test_tenant_app_and_principal_are_isolated(self):
        self.handle()
        for scope in [("t2", "a1", "u1"), ("t1", "a2", "u1"), ("t1", "a1", "u2")]:
            with self.subTest(scope=scope):
                self.assertEqual(self.handle(cache_scope=scope).cache_status, "stored")
        self.assertEqual(self.answer.calls, 4)

    def test_missing_trusted_scope_disables_cache(self):
        for scope in [None, ("", "a", "u"), ["t", "a", "u"]]:
            self.assertEqual(self.handle(cache_scope=scope).cache_status, "bypass")

    def test_language_and_version_invalidate(self):
        self.handle()
        self.assertEqual(self.handle(language="ru").cache_status, "stored")
        self.agent.cache_version = ("kb2", "policy1")
        self.assertEqual(self.handle().cache_status, "stored")
        self.agent.cache_version = ("kb2", "policy2")
        self.assertEqual(self.handle().cache_status, "stored")

    def test_changed_evidence_and_explicit_clear_invalidate(self):
        self.handle()
        self.search.docs[0].content = "Open the updated Purchases page and get your receipt."
        self.assertEqual(self.handle().cache_status, "stored")
        self.cache.clear()
        self.assertEqual(self.handle().cache_status, "stored")

    def test_ttl_boundary_does_not_slide_on_hit(self):
        self.handle()
        self.clock.now = 29
        self.assertEqual(self.handle().cache_status, "hit")
        self.clock.now = 30
        self.assertEqual(self.handle().cache_status, "stored")

    def test_lru_capacity_evicts_oldest(self):
        val = CachedAnswer("answer", ("source",))
        for key in [(1,), (2,)]:
            self.cache.put(key, val)
        self.cache.get((1,))
        self.cache.put((3,), val)
        self.assertIsNone(self.cache.get((2,)))
        self.assertEqual(self.cache.get((1,)), val)

    def test_no_evidence_or_low_confidence_cannot_use_warmed_answer(self):
        self.handle()
        self.search.docs = []
        self.assertEqual(self.handle().action, Action.ESCALATE)
        self.search.docs = [RetrievedDoc("receipt", "Current evidence", 0.1)]
        self.assertNotEqual(self.handle().action, Action.ANSWER)
        self.assertEqual(self.answer.calls, 1)

    def test_sensitive_unknown_and_modified_queries_bypass(self):
        self.handle()
        for text in [
            "Download invoice and refund me",
            "unblock account",
            "random",
            "do not download invoice",
            "Download invoice for order 123",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.handle(text=text).cache_status, "bypass")

    def test_classifier_cannot_expand_cache_allowlist(self):
        self.agent.classifier = FixedClassifier(Classification("documents", "receipt", 1, True))
        self.assertEqual(self.handle(text="refund my purchase").cache_status, "bypass")

    def test_review_and_clarification_cannot_hit_cache(self):
        self.handle()
        self.agent.classifier = FixedClassifier(Classification(requires_review=True))
        self.assertEqual(self.handle().action, Action.ESCALATE)
        self.agent.classifier = RuleClassifier()
        self.assertNotEqual(self.handle(needs_clarification=True).action, Action.ANSWER)

    def test_nonextractive_and_low_classifier_confidence_bypass(self):
        self.answer.extractive = False
        self.assertEqual(self.handle().cache_status, "bypass")
        self.answer.extractive = True
        self.agent.classifier = FixedClassifier(Classification("documents", "receipt", 0.8, True))
        self.assertEqual(self.handle().cache_status, "bypass")

    def test_cache_failures_do_not_prevent_uncached_answer(self):
        class Broken(AnswerCache):
            def get(self, key):
                raise OSError("cache unavailable")

        self.agent.cache = Broken()
        result = self.handle()
        self.assertEqual(result.action, Action.ANSWER)
        self.assertEqual(result.cache_status, "bypass")

    def test_invalid_classifier_fails_closed(self):
        self.agent.classifier = FixedClassifier({"topic": "documents"})
        self.assertEqual(self.handle().action, Action.ESCALATE)
        for score in [math.nan, math.inf, -0.1, 1.1]:
            with self.assertRaises(ValueError):
                Classification(confidence=score)

    def test_classifier_is_explicit_and_conservative(self):
        classifier = RuleClassifier()
        self.assertEqual(classifier.classify("Download invoice", "en").subtopic, "receipt")
        self.assertTrue(classifier.classify("Где скачать квитанцию?", "ru").cacheable)
        self.assertFalse(classifier.classify("refund", "en").cacheable)
        self.assertEqual(classifier.classify("unknown", "en").topic, "unknown")

    def test_sandbox_cache_and_event_replay_are_distinct(self):
        bot = Sandbox()
        try:
            event = dict(
                eventId="e1", conversationId="c", message="Download invoice", language="en"
            )
            first = bot.webhook(event)
            second = bot.webhook({**event, "eventId": "e2"})
            replay = bot.webhook({**event, "eventId": "e2"})
            self.assertEqual((first["cache_status"], second["cache_status"]), ("stored", "hit"))
            self.assertFalse(second["replay"])
            self.assertTrue(replay["replay"])
        finally:
            bot.close()

    def test_cache_write_failure_and_wrong_citation_do_not_store(self):
        class BrokenWrite(AnswerCache):
            def put(self, key, value):
                raise OSError("cache unavailable")

        self.agent.cache = BrokenWrite()
        self.assertEqual(self.handle().cache_status, "bypass")
        self.agent.cache = self.cache
        self.answer.last_source_ids = ["not-in-context"]
        self.assertEqual(self.handle().cache_status, "bypass")
        self.assertEqual(self.handle().cache_status, "bypass")

    def test_pending_followup_cannot_use_warmed_cache(self):
        self.handle()
        state = self.agent.store.get("c")
        state.clarify_pending = True
        self.agent.store.save("c", state)
        self.assertNotEqual(self.handle().cache_status, "hit")

    def test_cache_demo_uses_real_workflow(self):
        from support_agent.cache_demo import run

        result = run()
        self.assertEqual(
            [r["cache"] for r in result["records"]], ["stored", "hit", "stored", "stored"]
        )
        self.assertEqual(result["generation_calls"], 3)

    def test_invalid_cache_configuration_rejected(self):
        for ttl in [0, -1, math.inf, math.nan]:
            with self.assertRaises(ValueError):
                AnswerCache(ttl_seconds=ttl)
        with self.assertRaises(ValueError):
            AnswerCache(max_entries=0)
