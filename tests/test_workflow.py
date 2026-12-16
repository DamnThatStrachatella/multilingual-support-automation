import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from eval.end_to_end import evaluate
from support_agent.demo_admin import Operation, Request
from support_agent.workflow import Sandbox


def event(i, text="Списали дважды"):
    return dict(conversationId="cid", eventId=str(i), message=text)


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.bot = Sandbox(self.path)
        self.addCleanup(lambda: self.bot.close())

    def restart(self):
        self.bot.close()
        self.bot = Sandbox(self.path)

    def test_search(self):
        self.assertEqual(evaluate(False), [])

    def test_short_reply_after_restart(self):
        self.assertEqual(
            self.bot.webhook(event(1, "Не могу перенести запись"))["action"], "clarify"
        )
        self.restart()
        result = self.bot.webhook(event(2, "Не нашёл кнопку"))
        self.assertEqual(result["action"], "answer")
        self.assertEqual(result["sources"], ["move"])
        self.assertIn("Мои записи", result["answer"])

    def test_handoff(self):
        self.bot.webhook(event(1, "Не могу перенести запись"))
        result = self.bot.webhook(event(2, "Вижу две записи"))
        self.assertTrue(result["escalate"])
        self.assertEqual(self.bot.db.execute("SELECT status FROM tickets").fetchone()[0], "queued")

    def test_refund(self):
        self.bot.webhook({**event(1), "approved": True})
        req = Request(Operation.REFUND, "order", "client")
        with self.assertRaises(ValueError):
            self.bot.register("1", req, True)
        self.bot.assign("1")
        self.assertEqual(self.bot.register("1", req, True), "await_human")
        self.restart()
        with self.assertRaises(ValueError):
            self.bot.confirm_refund("1", Request(Operation.REFUND, "other", "client"))
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM effects").fetchone()[0], 0)
        self.assertEqual(self.bot.confirm_refund("1", req), "simulated")
        self.restart()
        self.assertEqual(self.bot.confirm_refund("1", req), "already_processed")
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM effects").fetchone()[0], 1)

    def test_duplicate_webhook(self):
        def send(_):
            bot = Sandbox(self.path)
            try:
                return bot.webhook(event(1))["replay"]
            finally:
                bot.close()

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(send, range(8))), 7)
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM tickets").fetchone()[0], 1)
        with self.assertRaises(ValueError):
            self.bot.webhook(event(1, "другой вопрос"))

    def test_restriction(self):
        self.bot.webhook(event(1, "Заблокировали аккаунт"))
        self.bot.assign("1")
        r = Request(Operation.RESTRICTION, "case", "client")
        self.assertEqual(self.bot.register("1", r, False), "review_with_check")
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM effects").fetchone()[0], 0)

    def test_issue(self):
        for i, op in enumerate((Operation.PURCHASE, Operation.RENT)):
            self.bot.webhook(event(i, "Покупка не пришла"))
            self.bot.assign(str(i))
            req = Request(op, "order", "customer")
            self.assertEqual(self.bot.register(str(i), req, True), "simulated")
            with self.assertRaises(sqlite3.IntegrityError):
                self.bot.register(str(i), req, True)
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM effects").fetchone()[0], 2)

    def test_risk_unknown(self):
        self.bot.webhook(event(1))
        self.bot.assign("1")
        r = Request(Operation.REFUND, "order", "client")
        self.assertEqual(self.bot.register("1", r, None), "manual_review")
        with self.assertRaises(ValueError):
            self.bot.confirm_refund("1", r)
