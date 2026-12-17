#!/usr/bin/env python3
"""Tests for the quoting pipeline. Standard library only: python3 -m unittest -v."""
import unittest

import pipeline as P


def run_named(name):
    brief, drafts = P.SCENARIOS[name]
    return P.run(brief, P.ScriptedPolicy(drafts))


class QuotingTests(unittest.TestCase):
    def test_clean_brief_is_priced(self):
        r = run_named("clean")
        self.assertEqual(r["status"], "quoted")
        self.assertEqual(r["price"], 360.0)
        self.assertEqual(r["hours"], 12)
        self.assertEqual(r["revisions"], 0)

    def test_ambiguous_brief_is_refused_not_guessed(self):
        r = run_named("ambiguous")
        self.assertEqual(r["status"], "refused")
        self.assertTrue(any("unknowns" in o for o in r["objections"]))
        self.assertNotIn("price", r)

    def test_invented_deadline_is_caught_then_corrected(self):
        r = run_named("hallucinated")
        self.assertEqual(r["status"], "quoted")
        self.assertEqual(r["revisions"], 1)
        self.assertEqual(r["price"], 240.0)
        first = [s for s in r["trace"].steps if s.agent == "critic"][0]
        self.assertIn("invented", first.detail)

    def test_critic_blocks_price_under_floor(self):
        trace = P.Trace()
        scope = {"deliverables": ["x"], "unknowns": [], "deadline": None}
        verdict = P.critic_agent(scope, {"priced": True, "price": 20.0, "hours": 1}, "x", trace)
        self.assertFalse(verdict["passed"])
        self.assertTrue(any("floor" in o for o in verdict["objections"]))

    def test_missing_hours_refuses_rather_than_estimating(self):
        trace = P.Trace()
        estimate = P.estimator_agent({"deliverables": ["a", "b"]}, {"hours": {"a": 2}}, trace)
        self.assertFalse(estimate["priced"])
        self.assertEqual(estimate["reason"], "hours missing")

    def test_token_budget_aborts_the_run(self):
        trace = P.Trace()
        with self.assertRaises(P.BudgetExceeded):
            for _ in range(100):
                trace.add("test", "spend", "burn", tokens=500)

    def test_budget_exceeded_surfaces_as_aborted_status(self):
        class Spendthrift(P.Policy):
            def propose(self, brief):
                return {"deliverables": ["x"], "hours": {"x": 1}, "unknowns": [], "deadline": None}

            def revise(self, draft, objections):
                return draft

        original = P.TOKEN_BUDGET
        P.TOKEN_BUDGET = 100
        try:
            r = P.run("tiny brief", Spendthrift())
        finally:
            P.TOKEN_BUDGET = original
        self.assertEqual(r["status"], "aborted")
        self.assertIn("budget", r["reason"])


class SchemaTests(unittest.TestCase):
    """A model returning the wrong shape must stop at the door, not three agents later."""

    def test_good_draft_passes(self):
        self.assertEqual(P.validate_draft({"deliverables": [], "hours": {}, "unknowns": []}), [])

    def test_missing_key_is_named(self):
        problems = P.validate_draft({"deliverables": [], "hours": {}})
        self.assertTrue(any("unknowns" in p for p in problems))

    def test_wrong_type_is_named(self):
        self.assertTrue(P.validate_draft("just a string")[0].startswith("expected an object"))
        problems = P.validate_draft({"deliverables": "scraper", "hours": {}, "unknowns": []})
        self.assertTrue(any("not a list" in p for p in problems))

    def test_negative_hours_are_rejected(self):
        problems = P.validate_draft({"deliverables": ["x"], "hours": {"x": -3}, "unknowns": []})
        self.assertTrue(any("negative" in p for p in problems))

    def test_run_aborts_on_a_bad_draft_instead_of_crashing(self):
        class Broken(P.Policy):
            def propose(self, brief):
                return {"deliverables": ["x"]}  # missing hours and unknowns

            def revise(self, draft, objections):
                return draft

        r = P.run("anything", Broken())
        self.assertEqual(r["status"], "aborted")
        self.assertIn("policy output rejected", r["reason"])


if __name__ == "__main__":
    unittest.main()
