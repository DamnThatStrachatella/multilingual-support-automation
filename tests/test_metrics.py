import unittest

from eval.metrics import aggregate, render


class MetricsHonesty(unittest.TestCase):
    def test_small_n_is_not_a_dataset_estimate(self):
        # Sparse metric example: three measured values out of fifty.
        rows = [{"m": None} for _ in range(47)] + [{"m": 0.8}, {"m": 0.9}, {"m": 0.7}]
        s = aggregate(rows, ["m"])[0]
        self.assertEqual(s.total, 50)
        self.assertEqual(s.n, 3)
        self.assertFalse(s.covers())
        self.assertIn("нет — только 3 из 50", render([s]))

    def test_full_coverage_is_usable(self):
        rows = [{"m": 0.5 + i / 100} for i in range(50)]
        s = aggregate(rows, ["m"])[0]
        self.assertTrue(s.covers())
        self.assertIsNotNone(s.mean)

    def test_mean_only_over_valid(self):
        rows = [{"m": 1.0}, {"m": None}, {"m": 0.0}]
        s = aggregate(rows, ["m"])[0]
        self.assertEqual(s.n, 2)
        self.assertEqual(s.mean, 0.5)
        self.assertEqual(s.zero_share, 0.5)

    def test_nan_treated_as_missing(self):
        rows = [{"m": float("nan")}, {"m": 0.5}]
        s = aggregate(rows, ["m"])[0]
        self.assertEqual(s.n, 1)


if __name__ == "__main__":
    unittest.main()
