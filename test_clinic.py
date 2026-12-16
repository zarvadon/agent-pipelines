#!/usr/bin/env python3
"""Tests for the clinic intake pipeline. python3 -m unittest -v"""
import unittest

import clinic_intake as C


class ClinicTests(unittest.TestCase):
    def test_booking_gets_real_slots(self):
        r = C.run(C.SCENARIOS["booking"])
        self.assertEqual(r["status"], "drafted_for_approval")
        self.assertIn("08:40", r["draft"])
        self.assertIn("15:20", r["draft"])

    def test_symptom_is_escalated_and_never_drafted(self):
        r = C.run(C.SCENARIOS["symptom"])
        self.assertEqual(r["status"], "escalated")
        self.assertIsNone(r["draft"])

    def test_billing_needs_the_invoice_number(self):
        r = C.run(C.SCENARIOS["billing"])
        self.assertEqual(r["status"], "needs_info")
        self.assertIn("[to confirm]", r["draft"])

    def test_the_word_number_is_not_a_clinical_term(self):
        # Regression: "invoice number" once matched the term "numb" and the
        # guard refused a billing reply that had nothing clinical in it.
        trace = C.Trace()
        self.assertFalse(C.CLINICAL_RE.search("please send the invoice number"))
        self.assertTrue(C.CLINICAL_RE.search("my knee is numb"))

    def test_invented_slot_is_refused(self):
        trace = C.Trace()
        draft = {"body": "We have 07:00 free.", "missing": []}
        verdict = C.guard_agent(draft, {"day": "mon", "offered": ["07:00"]}, trace)
        self.assertEqual(verdict["status"], "refused")
        self.assertTrue(any("not in the booking table" in p for p in verdict["problems"]))

    def test_clinical_wording_in_a_draft_is_refused(self):
        trace = C.Trace()
        draft = {"body": "Take two tablets for the pain.", "missing": []}
        verdict = C.guard_agent(draft, {"day": None, "offered": []}, trace)
        self.assertEqual(verdict["status"], "refused")

    def test_nothing_is_ever_approved_by_the_machine(self):
        for message in C.SCENARIOS.values():
            self.assertNotIn(C.run(message)["status"], {"sent", "approved"})

    def test_every_run_ends_holding_or_escalating(self):
        for message in C.SCENARIOS.values():
            r = C.run(message)
            actions = [s.action for s in r["trace"].steps]
            self.assertTrue("hold" in actions or "hand off" in actions)


if __name__ == "__main__":
    unittest.main()
