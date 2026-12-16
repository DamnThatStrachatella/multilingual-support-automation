"""Keep heuristic ranking evidence separate from clipped routing scores."""

import unittest

from support_agent.domain import RetrievedDoc
from support_agent.multilingual import PIVOT, Combined


def candidate(identifier, terms):
    return RetrievedDoc(
        identifier,
        "Synthetic public article",
        0.99,
        metadata={"terms": terms, "language": "de", "vector": 0.8},
    )


class RankingSaturationTests(unittest.TestCase):
    def test_specific_terms_break_clipped_tie_in_either_input_order(self):
        for reverse in [False, True]:
            with self.subTest(reverse=reverse):
                docs = [
                    candidate("purchase", [PIVOT["purchase"]]),
                    candidate("receipt", [PIVOT["purchase"], PIVOT["receipt"]]),
                ]
                if reverse:
                    docs.reverse()
                h = Combined()
                ranked = h.rerank("Belege meiner Bestellungen", docs)
                self.assertEqual(ranked[0].id, "receipt")
                self.assertEqual([d.rerank_score for d in ranked], [0.99, 0.99])
                self.assertGreater(ranked[0].metadata["ranking_score"], 1)
                self.assertEqual(h.assess("Belege meiner Bestellungen", ranked), "answer")

    def test_benchmark_records_vocabulary_and_retriever_hashes(self):
        import hashlib

        from eval.benchmark import ROOT, evaluate, load_cases

        report = evaluate(load_cases()[:1], ("combined",))
        resources = report["retrieval_resources_sha256"]
        for name in ("multilingual.py", "hybrid.py", "locales.tsv", "translations.tsv"):
            self.assertEqual(
                resources[name],
                hashlib.sha256((ROOT / "support_agent" / name).read_bytes()).hexdigest(),
            )

    def test_true_tie_still_clarifies(self):
        h = Combined()
        docs = [
            candidate("receipt", [PIVOT["receipt"]]),
            candidate("password", [PIVOT["password"]]),
        ]
        ranked = h.rerank("Beleg und Passwort", docs)
        self.assertEqual(h.assess("Beleg und Passwort", ranked), "clarify")

    def test_risk_still_wins_over_specific_ranking(self):
        h = Combined()
        docs = [
            candidate("receipt", [PIVOT["receipt"], PIVOT["purchase"]]),
            candidate("purchase", [PIVOT["purchase"]]),
        ]
        ranked = h.rerank("Beleg doppelt berechnet", docs)
        self.assertEqual(h.assess("Beleg doppelt berechnet", ranked), "review")

    def test_neural_adapter_uses_its_own_scores_not_stale_heuristics(self):
        class Reranker:
            def rerank(self, query, docs):
                docs[0].rerank_score = 0.9
                docs[1].rerank_score = 0.89
                return docs

        h = Combined(neural_reranker=Reranker())
        docs = [candidate("receipt", []), candidate("purchase", [])]
        docs[0].metadata["ranking_score"] = 10
        docs[1].metadata["ranking_score"] = 0
        ranked = h.rerank("Beleg", docs)
        self.assertEqual(h.assess("Beleg", ranked), "clarify")
