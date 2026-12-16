import unittest

from support_agent.multilingual import Combined
from support_agent.workflow import Sandbox


class Multilingual(unittest.TestCase):
    def setUp(self):
        self.bot = Sandbox()
        self.addCleanup(self.bot.close)

    def send(self, q, lang=None, eid="one"):
        return self.bot.webhook(dict(message=q, language=lang, eventId=eid, conversationId="case"))

    def test_localization(self):
        x = self.send("¿Cómo descargo la factura?", "es-MX")
        self.assertEqual(x["sources"], ["receipt"])
        self.assertIn("factura", x["answer"])

    def test_missing_locale(self):
        self.assertEqual(self.send("my password", "xx")["action"], "escalate")

    def test_followup(self):
        first = self.send("No puedo cambiar mi reserva", "es")
        self.assertEqual(first["action"], "clarify")
        self.assertIn("paso", first["clarifying_question"])
        self.assertEqual(self.send("Error", eid="two")["action"], "escalate")

    def test_risk(self):
        for i, (query, lang) in enumerate(
            [
                ("My refund never arrived", "en"),
                ("Cobro duplicado en mi factura", "es"),
                ("Pedido cobrado duas vezes", "pt"),
            ]
        ):
            self.assertTrue(self.send(query, lang, str(i))["escalate"])

    def test_conflicting_replay(self):
        self.send("factura", "es")
        with self.assertRaises(ValueError):
            self.send("factura", "pt")

    def test_fusion(self):
        docs, _ = Combined().retrieve("rēķins", "lv", 5)
        self.assertEqual(docs[0].id, "receipt")
        self.assertGreater(docs[0].metadata["bm25"], 0)
        self.assertGreater(docs[0].metadata["vector"], 0)
        self.assertGreater(docs[0].metadata["rrf"], 1 / 13)

    def test_unknown_text(self):
        self.assertEqual(self.send("晴れですか？")["action"], "escalate")
