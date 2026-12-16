import unittest

from eval.load import run


class LoadTests(unittest.TestCase):
    def test_bounded_local_smoke(self):
        report = run(8, 2)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["requests"], 8)
        self.assertEqual(report["errors"], 0)

    def test_limits_are_not_optional(self):
        for requests, workers in ((101, 2), (0, 1), (10, 5), (True, 1)):
            with self.subTest(requests=requests, workers=workers), self.assertRaises(ValueError):
                run(requests, workers)
