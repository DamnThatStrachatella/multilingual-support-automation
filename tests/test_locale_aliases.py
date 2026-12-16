"""Benchmark-informed vocabulary regressions; not a held-out quality evaluation."""

import unittest

from support_agent.multilingual import Combined, norm, translate
from support_agent.workflow import Sandbox


class LocaleAliasesTests(unittest.TestCase):
    def setUp(self):
        self.bot = Sandbox()
        self.addCleanup(self.bot.close)
        self.sequence = 0

    def send(self, query, language):
        self.sequence += 1
        return self.bot.webhook(
            dict(
                eventId=str(self.sequence),
                conversationId=str(self.sequence),
                message=query,
                language=language,
            )
        )

    def test_known_benchmark_receipt_and_reschedule_now_answer(self):
        for query, lang, source in [
            ("Wo finde ich den Beleg für meine Bestellung?", "de", "receipt"),
            ("Quero remarcar a minha reserva", "pt", "move"),
        ]:
            with self.subTest(query=query):
                result = self.send(query, lang)
                self.assertEqual(result["action"], "answer")
                self.assertEqual(result["sources"], [source])
                self.assertEqual(result["cache_status"], "bypass")

    def test_related_faq_variations_use_actual_sources(self):
        for query, lang, source in [
            ("Wo kann ich den Beleg herunterladen?", "de", "receipt"),
            ("Belege für meine Bestellungen", "de", "receipt"),
            ("Bisherige Bestellungen anzeigen", "de", "purchase"),
            ("Como remarcar a reserva?", "pt", "move"),
            ("Gostaria de remarcar meu agendamento", "pt", "move"),
            ("Quero cancelar a minha reserva", "pt", "cancel"),
        ]:
            with self.subTest(query=query):
                result = self.send(query, lang)
                self.assertEqual(result["action"], "answer")
                self.assertEqual(result["sources"], [source])

    def test_difficulty_is_not_mistaken_for_simple_faq(self):
        for query, lang in [
            ("Não consigo remarcar a minha reserva", "pt"),
            ("Ich kann die Buchung nicht verschieben", "de"),
        ]:
            with self.subTest(query=query):
                result = self.send(query, lang)
                self.assertEqual(result["action"], "clarify")
                self.assertTrue(result["skip_cache"])

    def test_risk_language_still_overrides_aliases(self):
        for query, lang in [
            ("Bestellung doppelt berechnet, wo ist mein Beleg?", "de"),
            ("Quero remarcar mas fui cobrado duas vezes", "pt"),
            ("Não recebi o reembolso da reserva", "pt"),
        ]:
            with self.subTest(query=query):
                result = self.send(query, lang)
                self.assertEqual(result["action"], "escalate")
                self.assertEqual(result["cache_status"], "bypass")
                self.assertIsNone(result["answer"])
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM effects").fetchone()[0], 0)

    def test_broad_booking_queries_remain_ambiguous(self):
        for query, lang in [("minha reserva", "pt"), ("meine Buchung", "de")]:
            with self.subTest(query=query):
                self.assertNotEqual(self.send(query, lang)["action"], "answer")

    def test_aliases_are_general_vocabulary_not_query_overrides(self):
        for token, lang, pivot in [
            ("Beleg", "de", "квитанция"),
            ("remarcar", "pt", "перенести"),
        ]:
            with self.subTest(token=token):
                self.assertEqual(translate(norm(token), lang), pivot)
        h = Combined()
        docs, _ = h.retrieve("Beleg", "de", 5)
        self.assertEqual(h.rerank("Beleg", docs)[0].id, "receipt")
