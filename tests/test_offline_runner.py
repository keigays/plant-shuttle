import unittest
from tools.run_offline import summarize


class RunnerTests(unittest.TestCase):
    def test_success(self):
        self.assertEqual(summarize("Ran 3 tests in 0.001s\n\nOK\n", 0),
                         {"count": 3, "exit_code": 0, "status": "passed"})

    def test_zero(self):
        self.assertEqual(summarize("Ran 0 tests in 0.001s\n\nOK\n", 0)["status"], "failed")

    def test_failure_and_timeout(self):
        for code in (1, None):
            self.assertEqual(summarize("Ran 1 test in 0.1s\nOK\n", code)["status"], "failed")

    def test_missing_or_ambiguous_count(self):
        for log in ("OK\n", "Ran 1 test in 0.1s\nRan 2 tests in 0.1s\nOK\n"):
            self.assertEqual(summarize(log, 0)["status"], "failed")
