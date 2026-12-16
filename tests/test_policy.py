import unittest

from support_agent.config import Thresholds
from support_agent.domain import Action
from support_agent.policy import PolicyInput, after_generation, decide

T = Thresholds()


def d(**kw):
    base = dict(has_documents=True, confidence=0.9)
    base.update(kw)
    return decide(PolicyInput(**base), T)


class PolicyBoundaries(unittest.TestCase):
    def test_no_documents_escalates(self):
        self.assertEqual(d(has_documents=False).action, Action.ESCALATE)
        self.assertFalse(d(has_documents=False).set_clarify_pending)

    def test_off_topic_and_unanswerable_escalates(self):
        self.assertEqual(d(off_topic=True, answerable=False).action, Action.ESCALATE)

    def test_off_topic_but_answerable_is_not_escalated_here(self):
        # An off_topic flag alone does not force escalation when evidence exists.
        self.assertEqual(d(off_topic=True, answerable=True, confidence=0.9).action, Action.ANSWER)

    def test_boundary_escalate_exact(self):
        self.assertEqual(d(confidence=0.50).action, Action.ESCALATE)

    def test_just_above_escalate_clarifies(self):
        self.assertEqual(d(confidence=0.51).action, Action.CLARIFY)

    def test_just_below_clarify_clarifies(self):
        self.assertEqual(d(confidence=0.69999).action, Action.CLARIFY)

    def test_boundary_answer_exact(self):
        self.assertEqual(d(confidence=0.70).action, Action.ANSWER)

    def test_needs_clarification_overrides_high_confidence(self):
        self.assertEqual(d(confidence=0.95, needs_clarification=True).action, Action.CLARIFY)

    def test_mid_after_clarify_escalates(self):
        r = d(confidence=0.6, clarify_pending=True)
        self.assertEqual(r.action, Action.ESCALATE)
        self.assertFalse(r.set_clarify_pending)

    def test_needs_clarification_after_clarify_escalates(self):
        r = d(confidence=0.95, needs_clarification=True, clarify_pending=True)
        self.assertEqual(r.action, Action.ESCALATE)

    def test_clarify_sets_flag(self):
        self.assertTrue(d(confidence=0.6).set_clarify_pending)

    def test_answer_and_escalate_clear_flag(self):
        self.assertFalse(d(confidence=0.9).set_clarify_pending)
        self.assertFalse(d(confidence=0.2).set_clarify_pending)


class PostGeneration(unittest.TestCase):
    def test_empty_answer_becomes_escalation(self):
        ok, why = after_generation(True, "", 10)
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_short_answer_becomes_escalation(self):
        self.assertFalse(after_generation(True, "ок", 10)[0])

    def test_good_answer_ok(self):
        self.assertTrue(after_generation(True, "Достаточно длинный ответ.", 10)[0])

    def test_non_answer_untouched(self):
        self.assertTrue(after_generation(False, "", 10)[0])


if __name__ == "__main__":
    unittest.main()
