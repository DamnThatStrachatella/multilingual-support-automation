import unittest

from support_agent.config import Settings
from support_agent.domain import RetrievedDoc
from support_agent.retrieval import compute_reranked, retrieval_confidence

S = Settings()


def doc(i, sim=None, rr=None):
    return RetrievedDoc(i, "x" * 40, similarity=sim, rerank_score=rr)


class RetrievalConfidence(unittest.TestCase):
    def test_no_docs(self):
        c, kept, _ = retrieval_confidence([], False, S)
        self.assertEqual((c, kept), (0.0, []))

    def test_no_rerank_averages_top3(self):
        docs = [doc("a", 0.9), doc("b", 0.6), doc("c", 0.3), doc("d", 0.1)]
        c, kept, _ = retrieval_confidence(docs, False, S)
        self.assertAlmostEqual(c, (0.9 + 0.6 + 0.3) / 3, places=3)
        self.assertEqual(len(kept), 3)

    def test_no_rerank_without_scores_is_not_inflated(self):
        docs = [doc("a"), doc("b")]
        c, kept, _note = retrieval_confidence(docs, False, S)
        self.assertEqual(c, 0.0)
        self.assertEqual(kept, [])

    def test_rerank_high_keeps_by_relative_gap(self):
        docs = [doc("a", rr=0.80), doc("b", rr=0.50), doc("c", rr=0.56)]
        c, kept, _ = retrieval_confidence(docs, True, S)
        self.assertAlmostEqual(c, 0.80, places=3)
        ids = [d.id for d in kept]
        self.assertIn("c", ids)  # 0.80-0.25=0.55 <= 0.56
        self.assertNotIn("b", ids)  # 0.50 < 0.55: discard the document.

    def test_rerank_low_falls_back_to_similarity(self):
        docs = [doc("a", sim=0.4, rr=0.005), doc("b", sim=0.35, rr=0.004)]
        c, kept, _note = retrieval_confidence(docs, True, S)
        self.assertAlmostEqual(c, (0.4 + 0.35) / 2, places=3)
        self.assertEqual({d.id for d in kept}, {"a", "b"})

    def test_rerank_low_without_similar_docs_escalates_zone(self):
        docs = [doc("a", sim=0.1, rr=0.001)]
        c, kept, _ = retrieval_confidence(docs, True, S)
        self.assertEqual(c, 0.001)
        self.assertEqual(kept, [])

    def test_compute_reranked_sorts(self):
        docs = [doc("a", rr=0.2), doc("b", rr=0.9)]
        self.assertEqual([d.id for d in compute_reranked(docs)], ["b", "a"])


if __name__ == "__main__":
    unittest.main()
