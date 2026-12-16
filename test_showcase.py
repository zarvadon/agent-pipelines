#!/usr/bin/env python3
"""Smoke test: the screen-share script runs end to end and says the honest thing."""
import io
import unittest
from contextlib import redirect_stdout

import showcase


class ShowcaseTests(unittest.TestCase):
    def test_showcase_runs_and_prints_both_demos(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = showcase.main()
        out = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("DEMO 1", out)
        self.assertIn("DEMO 2", out)
        self.assertIn("None of them sent anything", out)
        self.assertIn("DECISION:", out)

    def test_every_decision_is_a_refusal_escalation_or_a_hold(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            showcase.main()
        decisions = [line for line in buf.getvalue().splitlines() if "DECISION:" in line]
        self.assertTrue(decisions)
        for line in decisions:
            self.assertFalse("sent" in line.lower() and "nothing" not in line.lower(),
                             f"a decision line claims a send: {line}")


if __name__ == "__main__":
    unittest.main()
