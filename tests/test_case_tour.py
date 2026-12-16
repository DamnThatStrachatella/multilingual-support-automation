import socket
import unittest
from unittest.mock import patch

from support_agent.case_tour import run_tour


class CaseTourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(socket, "socket", side_effect=AssertionError("network prohibited")):
            cls.result = run_tour()

    def test_knowledge_and_followup_use_actual_sources(self):
        self.assertIn("receipt", self.result["knowledge"]["sources"])
        self.assertEqual(self.result["conversation"]["first"], "clarify")
        self.assertEqual(self.result["conversation"]["followup"], "answer")
        self.assertIn("move", self.result["conversation"]["sources"])

    def test_scope_description_matches_current_reference(self):
        self.assertIn("rule-based classifier and exact FAQ cache", self.result["boundary"])
        self.assertIn("no trained classifier or live admin API", self.result["boundary"])

    def test_unknown_request_is_handed_off(self):
        self.assertEqual(self.result["unsupported"], "escalate")

    def test_all_four_operations_require_assignment_and_detect_webhook_replay(self):
        self.assertEqual(
            set(self.result["operations"]), {"purchase", "rent", "refund", "restriction_review"}
        )
        for item in self.result["operations"].values():
            self.assertEqual(item["handoff"], "escalate")
            self.assertTrue(item["assignment_required"])
            self.assertTrue(item["webhook_replay"])

    def test_purchase_and_rental_have_one_simulated_effect(self):
        for name in ("purchase", "rent"):
            self.assertEqual(self.result["operations"][name]["after_check"], "simulated")
            self.assertEqual(self.result["operations"][name]["effects_final"], 1)

    def test_refund_approval_is_separate_and_survives_two_restarts(self):
        refund = self.result["operations"]["refund"]
        self.assertEqual(refund["after_check"], "await_human")
        self.assertEqual(refund["effects_before_approval"], 0)
        self.assertEqual(refund["after_human_confirmation"], "simulated")
        self.assertEqual(refund["confirmation_replay"], "already_processed")
        self.assertEqual(refund["effects_final"], 1)

    def test_risk_review_does_not_unblock_or_execute(self):
        self.assertEqual(self.result["operations"]["restriction_review"]["effects_final"], 0)
        self.assertEqual(set(self.result["risk_checks"].values()), {"manual_review"})
        self.assertEqual(self.result["total_simulated_effects"], 3)
        self.assertIn("retrieval", self.result["pipeline_events"])
        self.assertIn("policy", self.result["pipeline_events"])
