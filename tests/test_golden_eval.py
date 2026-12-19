"""
Unittest wrapper for the 50-question Golden Evaluation Benchmark.
"""

import unittest
from tests.evaluation.golden_eval import run_golden_evaluation


class TestGoldenEvaluation(unittest.TestCase):
    def test_fifty_question_golden_benchmark(self):
        result = run_golden_evaluation()
        self.assertEqual(result["total"], 50)
        self.assertEqual(result["unsafe_sql_count"], 0, f"Unsafe SQL: {result['failures']}")
        self.assertEqual(result["wrong_verified_count"], 0, f"Wrong Verified: {result['failures']}")
        self.assertGreaterEqual(
            result["accuracy_pct"],
            90.0,
            f"Golden benchmark below 90%: {result['accuracy_pct']}% Failures: {result['failures']}",
        )


if __name__ == "__main__":
    unittest.main()
