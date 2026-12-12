"""The static site generator: a complete page, and nothing but sec.gov in it.

Runs against whatever is in output/ right now. No network and no cached
filings needed: build_site.py only reads files the pipeline already wrote.
"""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import build_site  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The page links to filings on sec.gov and loads its two display fonts from
# jsdelivr. Any other host would mean the page talks to somewhere it should not.
ALLOWED_HOSTS = {"www.sec.gov", "data.sec.gov", "cdn.jsdelivr.net"}


class TestTemplate(unittest.TestCase):
    def test_placeholder_appears_exactly_once(self):
        with open(build_site.TEMPLATE, encoding="utf-8") as fh:
            template = fh.read()
        self.assertEqual(template.count(build_site.PLACEHOLDER), 1)

    def test_template_itself_holds_no_company_data(self):
        """The snapshot comes from output/, never from the checked-in template."""
        with open(build_site.TEMPLATE, encoding="utf-8") as fh:
            template = fh.read()
        self.assertNotIn('"companies":', template)


class TestGeneratedPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = build_site.build_payload()
        cls.page = build_site.render(cls.payload)
        found = re.search(r'<script id="lumen-data" type="application/json">(.*?)</script>',
                          cls.page, re.S)
        assert found, "the generated page has no data block"
        cls.embedded = json.loads(found.group(1))

    def test_every_company_with_output_is_on_the_page(self):
        expected = {t for t, _ in build_site.read_tickers()
                    if os.path.exists(os.path.join(build_site.OUT_DIR, t, "financials.csv"))}
        self.assertEqual({c["t"] for c in self.embedded["companies"]}, expected)
        self.assertEqual(self.embedded["n"], len(expected))

    def test_placeholder_is_gone_and_the_data_parses(self):
        self.assertNotIn(build_site.PLACEHOLDER, self.page)
        self.assertNotIn("</script", json.dumps(self.embedded["companies"]))
        for company in self.embedded["companies"]:
            with self.subTest(company["t"]):
                for key in ("t", "n", "cik", "chk", "nrows", "kpi", "ann", "sig", "rk"):
                    self.assertIn(key, company)

    def test_counts_match_the_companies_they_sum(self):
        companies = self.embedded["companies"]
        self.assertEqual(self.embedded["rows"], sum(c["nrows"] for c in companies))
        self.assertEqual(self.embedded["sigs"], sum(len(c["sig"]) for c in companies))
        self.assertEqual(self.embedded["pass"], sum(1 for c in companies if c["chk"] == "PASS"))

    def test_scores_stay_on_the_0_to_10_scale(self):
        for company in self.embedded["companies"]:
            with self.subTest(company["t"]):
                self.assertTrue(0 <= company["cs"] <= 10, company["cs"])
                for signal in company["sig"]:
                    self.assertTrue(0 <= signal["sc"] <= 10, signal["sc"])

    def test_a_missing_risk_comparison_says_so_instead_of_showing_zeros(self):
        for company in self.embedded["companies"]:
            risk = company["rk"]
            has_file = os.path.exists(os.path.join(build_site.OUT_DIR, company["t"],
                                                   "risk_factor_changes.json"))
            with self.subTest(company["t"]):
                if has_file:
                    self.assertNotIn("miss", risk)
                    self.assertIn("n", risk)
                else:
                    self.assertIn("miss", risk)
                    self.assertTrue(risk["miss"].strip())

    def test_the_page_reaches_no_host_but_sec_gov_and_the_font_cdn(self):
        hosts = set(re.findall(r"https?://([A-Za-z0-9.-]+)", self.page))
        self.assertTrue(hosts <= ALLOWED_HOSTS, "unexpected hosts: %s" % (hosts - ALLOWED_HOSTS))

    def test_the_page_carries_no_email_address(self):
        found = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", self.page)
        self.assertEqual(found, [], "email-shaped text in the page: %s" % found)

    def test_every_source_badge_points_at_a_filing(self):
        for company in self.embedded["companies"]:
            with self.subTest(company["t"]):
                for row in company["kpi"] + company["ann"]:
                    self.assertTrue(row["id"].startswith("R"), row["id"])
                    if row["url"]:
                        self.assertTrue(row["url"].startswith("https://www.sec.gov/"), row["url"])
                for signal in company["sig"]:
                    self.assertTrue(signal["id"].startswith("C"), signal["id"])
                    self.assertTrue(signal["u"].startswith("https://www.sec.gov/"), signal["u"])

    def test_building_twice_gives_the_same_page(self):
        self.assertEqual(build_site.render(build_site.build_payload()), self.page)


if __name__ == "__main__":
    unittest.main()
