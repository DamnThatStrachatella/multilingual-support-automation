import unittest

from support_agent import Action, Inquiry, RetrievedDoc, SupportAgent
from support_agent.config import Settings
from support_agent.llm import FakeAnswerer
from support_agent.memory import ConversationState, InMemoryStateStore
from support_agent.observability import ListObserver

S = Settings()


class Fixed:
    def __init__(self, docs):
        self.docs = docs

    def search(self, q, top_k):
        return self.docs[:top_k]


def docs(*pairs):
    return [RetrievedDoc(i, "x" * 40, similarity=s) for i, s in pairs]


def build(store, retrieval, answer="Достаточно длинный учебный ответ."):
    obs = ListObserver()
    return SupportAgent(retrieval, FakeAnswerer(answer=answer), None, store, S, obs), obs


class AgentFlow(unittest.TestCase):
    def test_clarify_then_escalate(self):
        store = InMemoryStateStore()
        agent, _ = build(store, Fixed(docs(("d1", 0.6), ("d2", 0.55))))
        r1 = agent.handle(Inquiry("Не могу перенести", "c", intent_confidence=0.5))
        self.assertEqual(r1.action, Action.CLARIFY)
        self.assertTrue(store.get("c").clarify_pending)
        r2 = agent.handle(Inquiry("После выбора даты", "c", intent_confidence=0.5))
        self.assertEqual(r2.action, Action.ESCALATE)
        self.assertFalse(store.get("c").clarify_pending)  # Terminal decisions clear the flag.

    def test_high_confidence_answers_and_clears_flag(self):
        store = InMemoryStateStore()
        store.save("c", ConversationState(clarify_pending=True))
        agent, _ = build(store, Fixed(docs(("d1", 0.95), ("d2", 0.9))))
        r = agent.handle(Inquiry("Как вывести", "c", intent_confidence=0.9))
        self.assertEqual(r.action, Action.ANSWER)
        self.assertFalse(store.get("c").clarify_pending)

    def test_empty_answer_escalates_and_clears_flag(self):
        store = InMemoryStateStore()
        store.save("c", ConversationState(clarify_pending=True))
        agent, _obs = build(store, Fixed(docs(("d1", 0.95))), answer="")
        r = agent.handle(Inquiry("Как вывести", "c", intent_confidence=0.9))
        self.assertEqual(r.action, Action.ESCALATE)
        self.assertTrue(r.needs_review)
        self.assertFalse(store.get("c").clarify_pending)

    def test_no_docs_clears_stuck_flag(self):
        # Regression: this path must clear pending clarification.
        store = InMemoryStateStore()
        store.save("c", ConversationState(clarify_pending=True))
        agent, _ = build(store, Fixed([]))
        r = agent.handle(
            Inquiry("Погода", "c", off_topic=True, answerable=False, intent_confidence=0.9)
        )
        self.assertEqual(r.action, Action.ESCALATE)
        self.assertFalse(store.get("c").clarify_pending)

    def test_off_topic_but_answerable_with_docs_can_answer(self):
        store = InMemoryStateStore()
        agent, _ = build(store, Fixed(docs(("d1", 0.95))))
        r = agent.handle(
            Inquiry("Зачем очки", "c", off_topic=True, answerable=True, intent_confidence=0.9)
        )
        self.assertEqual(r.action, Action.ANSWER)


if __name__ == "__main__":
    unittest.main()
