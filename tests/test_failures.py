import sys
import unittest

from helpers import KIT

sys.path.insert(0, str(KIT / "hooks"))
from lib import phase  # noqa: E402


class Failures(unittest.TestCase):
    """What each common runner prints for a test that did not pass."""

    def test_pytest_names_errors_without_a_colon(self):
        out = ("FAILED tests/test_a.py::test_one - assert 1 == 2\n"
               "ERROR tests/test_b.py::test_two - RuntimeError: no fixture\n"
               "ERROR tests/test_c.py - ImportError: no module\n")
        self.assertEqual(phase.failures(out), ["tests/test_a.py::test_one", "tests/test_b.py::test_two", "tests/test_c.py"])

    def test_unittest(self):
        out = "FAIL: test_one (test_a.Case.test_one)\nERROR: test_two (test_a.Case.test_two)\n"
        self.assertEqual(phase.failures(out), ["test_one (test_a.Case.test_one)", "test_two (test_a.Case.test_two)"])

    def test_dotnet(self):
        out = "  Failed Pricing.Tests.QuoteTests.Rounds_half_up [12 ms]\n  Passed Pricing.Tests.QuoteTests.Other [1 ms]\n"
        self.assertEqual(phase.failures(out), ["Pricing.Tests.QuoteTests.Rounds_half_up"])

    def test_jest_gives_the_same_name_whatever_the_time(self):
        a = "FAIL src/quote.test.js\n  \u2715 rounds half up (5 ms)\n  \u2713 other (1 ms)\n"
        b = "FAIL src/quote.test.js\n  \u2715 rounds half up (12 ms)\n"
        self.assertEqual(phase.failures(a), ["rounds half up", "src/quote.test.js"])
        self.assertEqual(phase.failures(a), phase.failures(b))

    def test_a_log_line_is_not_a_test(self):
        self.assertEqual(phase.failures("ERROR could not reach the queue\nERROR:root:retrying\n"), [])
        self.assertEqual(phase.failures("ERROR    app.db:db.py:32 Database unavailable: OperationalError\n"), [])     # a log that pytest captured


if __name__ == "__main__":
    unittest.main()
