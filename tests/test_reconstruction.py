import unittest

from support_agent import Action, Inquiry, RetrievedDoc, SupportAgent
from support_agent.demo_admin import DemoAdmin, Operation, Request
from support_agent.memory import InMemoryStateStore


class Fake:
    def search(self, q, top_k):
        self.query = q
        return [
            RetrievedDoc("demo", "steps", similarity=0.99 if "button" in q and "move" in q else 0.6)
        ]

    def clarify(self, *args):
        return "Which step?"

    def answer(self, q, docs, lang):
        self.lang = lang
        return "A valid synthetic instruction"


class Flow(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.store = InMemoryStateStore()
        self.agent = SupportAgent(self.fake, self.fake, store=self.store)

    def test_followup(self):
        self.assertEqual(
            self.agent.handle(Inquiry("move", "one", language="en")).action, Action.CLARIFY
        )
        self.assertEqual(self.agent.handle(Inquiry("button", "one")).action, Action.ANSWER)
        self.assertEqual(self.fake.lang, "en")
        self.assertEqual(self.agent.handle(Inquiry("button", "two")).action, Action.CLARIFY)
        self.assertNotIn("move", self.fake.query)

    def test_read_failure(self):
        self.store.get = lambda cid: 1 / 0
        self.assertEqual(self.agent.handle(Inquiry("move", "one")).reason, "state_read_failed")

    def test_write_failure(self):
        self.store.save = lambda *args: 1 / 0
        self.assertEqual(self.agent.handle(Inquiry("move", "one")).action, Action.ESCALATE)
        self.assertFalse(self.store.get("one").clarify_pending)

    def test_empty_clarification(self):
        self.fake.clarify = lambda *args: " "
        self.assertEqual(self.agent.handle(Inquiry("move", "one")).action, Action.ESCALATE)

    def test_pipeline_failure(self):
        self.fake.search = lambda *args, **kw: 1 / 0
        self.assertEqual(self.agent.handle(Inquiry("move", "one")).reason, "pipeline_failed")

    def test_actions(self):
        for op in Operation:
            admin = DemoAdmin()
            req = Request(op, "order", "customer")
            admin.eligible.add(req)
            admin.risk_clear["customer"] = False
            if op is Operation.RESTRICTION:
                self.assertEqual(admin.process(req), "review_with_check")
                self.assertFalse(admin.effects)
                continue
            self.assertEqual(admin.process(req), "manual_review")
            admin.risk_clear["customer"] = True
            if op is Operation.REFUND:
                admin.approved.add(Request(op, "different", "customer"))
                self.assertEqual(admin.process(req), "await_human")
                self.assertFalse(admin.effects)
                admin.approved.add(req)
            self.assertEqual(admin.process(req), "simulated")
            self.assertEqual(admin.process(req), "already_processed")
            self.assertEqual(len(admin.effects), 1)
