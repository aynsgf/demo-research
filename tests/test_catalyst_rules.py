"""Catalyst scoring rules: expected scores, and catalysts.py and check.py agree.

No network and no cached filings needed: the rules work on single sentences.
Sentences below are written for the test; they are not taken from filings.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import catalysts  # noqa: E402
import check  # noqa: E402

CO = "ACME HOLDINGS INC"

CASES_502 = [
    # sentence, company, expected (subtype, score, scope)
    ("On June 1, 2026, Jane Doe resigned as Chief Financial Officer of the Company.", CO,
     ("csuite_departure", 8, "parent_c_suite")),
    ("Acme's President and Chief Executive Officer, John Roe, will step down effective July 1, 2026.", CO,
     ("csuite_departure", 8, "parent_c_suite")),
    ("The current President and CEO of PT, Mr. Ken West, age 49, will depart from the Company on August 31, 2026.",
     "HONEYWELL INTERNATIONAL INC", ("csuite_departure", 5, "subsidiary_or_spinoff")),
    ("Mr. Lee will resign as an executive officer of the Company and will serve as Chief Executive "
     "Officer of Acme Aerospace after the spin-off.", CO, ("csuite_departure", 5, "subsidiary_or_spinoff")),
    ("Ms. Park will step down as Chief Financial Officer of the Company's Aerospace segment.", CO,
     ("csuite_departure", 5, "subsidiary_or_spinoff")),
    ("The Board appointed Ann Kim as Chief Operating Officer of Acme Holdings, Inc., effective May 1, 2026.", CO,
     ("appointment", 5, "parent_c_suite")),
    ("The Board appointed Sam Cho as Chief Financial Officer of the Acme Robotics division.", CO,
     ("appointment", 3, "subsidiary_or_spinoff")),
    ("Dr. Ray, President and Chief Executive Officer of Other Corporation, was appointed to serve as an "
     "independent director of the Company.", CO, ("appointment", 5, "board")),
    ("Upon a qualifying termination of employment, the Chief Executive Officer will receive severance.", CO,
     ("other_502", 3, "n/a")),
]

CASES_401 = [
    ("On March 1, 2026, the Audit Committee dismissed Old & Co. LLP as the Company's independent auditor.", True),
    ("Old & Co. LLP informed the Company that it declined to stand for re-election as auditor.", True),
    ("Old & Co. LLP resigned as the Company's independent registered public accounting firm.", True),
    ("The Company has had a disagreement with Old & Co. LLP on a matter of revenue recognition.", True),
    ("During the two most recent fiscal years there were no disagreements with Old & Co. LLP on any "
     "matter of accounting principles or practices.", False),
    ("The Audit Committee approved the engagement of New & Co. LLP as the Company's auditor for fiscal 2027.", False),
]


class CatalystRules(unittest.TestCase):
    def test_502_scores_and_scope(self):
        for sentence, company, want in CASES_502:
            with self.subTest(sentence=sentence[:60]):
                r = catalysts.score_502(sentence, company)
                # None = no rule matched; catalysts.py then applies OTHER_502 for the section
                sub, score, _rule, scope = r if r else catalysts.OTHER_502 + ("n/a",)
                self.assertEqual((sub, score, scope), want)
                self.assertEqual(check.score_502(sentence, company), want, "check.py disagrees with catalysts.py")

    def test_401_severity(self):
        for sentence, severe in CASES_401:
            with self.subTest(sentence=sentence[:60]):
                self.assertEqual(catalysts.auditor_severe(sentence), severe)
                self.assertEqual(check.auditor_severe(sentence), severe, "check.py disagrees with catalysts.py")
        self.assertEqual((catalysts.AUDITOR_SEVERE_SCORE, catalysts.AUDITOR_ROUTINE_SCORE), (10, 4))

    def test_401_scan_picks_severe_sentence(self):
        text = ("Item 4.01 Changes in Registrant's Certifying Accountant. The Audit Committee approved the "
                "engagement of New & Co. LLP as auditor. On March 1, 2026, the Audit Committee dismissed "
                "Old & Co. LLP as auditor. SIGNATURES")
        s, _w, sub, score, _rule, _scope = catalysts.scan_item(text, "4.01", CO)
        self.assertEqual((sub, score), ("auditor_dismissal", 10))
        self.assertIn("dismissed", s)
        routine = text.replace("On March 1, 2026, the Audit Committee dismissed Old & Co. LLP as auditor. ", "")
        self.assertEqual(catalysts.scan_item(routine, "4.01", CO)[2:4], ("auditor_rotation", 4))

    def test_risk_surge_thresholds_match(self):
        self.assertEqual((catalysts.RISK_SURGE_MIN_NEW, catalysts.RISK_SURGE_MAX_OVERLAP,
                          catalysts.RISK_SURGE_MIN_WORDS),
                         (check.SURGE_MIN, check.SURGE_OVERLAP, check.SURGE_WORDS))
        self.assertEqual(catalysts.RISK_SURGE_MIN_NEW, 5)


if __name__ == "__main__":
    unittest.main()
