"""CompsCluster: the K-Means page is self-contained, honest about its data,
and really does implement the algorithm itself.

The page is a static file with no build step, so these checks read it off
disk. They cannot run the JavaScript, so they check the things that can go
wrong silently: a clustering library sneaking in, the invented dataset
losing its warning label, a stray email, or the dataset drifting out of the
shape the app expects.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "comps", "index.html")
LUMEN = os.path.join(ROOT, "docs", "index.html")

# Only the two display fonts come from outside, from the same CDN the LUMEN
# page already uses. Anything else would mean the page phones somewhere new.
ALLOWED_HOSTS = {"cdn.jsdelivr.net"}

# The whole point of the exercise is that the algorithm is written out, so
# none of these may appear.
BANNED_LIBS = [
    "scikit-learn", "sklearn", "ml5", "tensorflow", "@tensorflow",
    "skmeans", "kmeans.js", "ml-kmeans", "density-clustering", "simple-statistics",
]

# Functions that have to be in the file for the maths to be the page's own.
REQUIRED_FUNCS = [
    "function distance(",          # Euclidean and Manhattan
    "function seedPlusPlus(",      # K-Means++
    "function seedRandom(",        # random seeding
    "function assignAll(",         # assignment step
    "function updateCentroids(",   # update step
    "function wcss(",              # inertia
    "function columnStats(",       # z-score, part one
    "function standardize(",       # z-score, part two
    "function median(",
    "function mean(",
    "function runToConvergence(",  # used by the elbow chart
]


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestPageIsSelfContained(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = read(PAGE)

    def test_page_exists_and_is_one_file(self):
        self.assertTrue(os.path.isfile(PAGE))
        self.assertGreater(len(self.page), 20000)
        # No local scripts or stylesheets to go missing on a static host.
        for src in re.findall(r'<script[^>]+src="([^"]+)"', self.page):
            self.fail("the page pulls in a script: " + src)

    def test_only_allowed_hosts(self):
        hosts = set(re.findall(r"https?://([a-zA-Z0-9.\-]+)", self.page))
        self.assertEqual(hosts - ALLOWED_HOSTS, set())

    def test_no_clustering_library(self):
        low = self.page.lower()
        for lib in BANNED_LIBS:
            with self.subTest(lib=lib):
                self.assertNotIn(lib, low)

    def test_algorithm_is_written_out(self):
        for fn in REQUIRED_FUNCS:
            with self.subTest(fn=fn):
                self.assertIn(fn, self.page)

    def test_no_email_anywhere(self):
        self.assertEqual(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", self.page), [])


class TestDataset(unittest.TestCase):
    """The forty companies are invented, but they still have to be well formed."""

    @classmethod
    def setUpClass(cls):
        page = read(PAGE)
        block = page[page.index("var DATA = ["):page.index("var SECTORS")]
        cls.rows = []
        for m in re.finditer(
            r"\{t:'([^']+)',\s*n:(?:'([^']*)'|\"([^\"]*)\"),\s*s:(\d),\s*g:\s*(-?[\d.]+),"
            r"\s*m:\s*(-?[\d.]+),\s*v:\s*(-?[\d.]+),\s*c:\s*(-?[\d.]+)\}",
            block,
        ):
            cls.rows.append({
                "t": m.group(1), "n": m.group(2) or m.group(3), "s": int(m.group(4)),
                "g": float(m.group(5)), "m": float(m.group(6)),
                "v": float(m.group(7)), "c": float(m.group(8)),
            })

    def test_forty_companies(self):
        self.assertEqual(len(self.rows), 40)

    def test_four_sectors_of_ten(self):
        counts = {}
        for r in self.rows:
            counts[r["s"]] = counts.get(r["s"], 0) + 1
        self.assertEqual(counts, {0: 10, 1: 10, 2: 10, 3: 10})

    def test_tickers_are_unique(self):
        tickers = [r["t"] for r in self.rows]
        self.assertEqual(len(set(tickers)), len(tickers))

    def test_every_company_has_a_name(self):
        for r in self.rows:
            with self.subTest(t=r["t"]):
                self.assertTrue(r["n"].strip())

    def test_metrics_are_in_range(self):
        """Nothing silly: a margin over 100%, a negative multiple, a zero cap."""
        for r in self.rows:
            with self.subTest(t=r["t"]):
                self.assertTrue(-20 <= r["g"] <= 100, "growth")
                self.assertTrue(0 < r["m"] <= 100, "margin")
                self.assertTrue(0 < r["v"] <= 150, "EV/EBITDA")
                self.assertTrue(0 < r["c"] <= 5000, "market cap")

    def test_sectors_have_distinct_centres_but_do_overlap(self):
        """Growth vs multiple has to show structure, or the demo is dull — but the
        sectors must NOT separate perfectly, or clustering would be a trivial
        relabelling of a column the algorithm never sees. Costco above Salesforce
        on EV/EBITDA is exactly the kind of overlap that makes the groups earn
        their names."""
        def med(vals):
            v = sorted(vals)
            return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
        saas = [r["v"] for r in self.rows if r["s"] == 0]
        retail = [r["v"] for r in self.rows if r["s"] == 2]
        self.assertGreater(med(saas), med(retail) * 2)      # clearly different centres
        self.assertLess(min(saas), max(retail))             # but the ranges overlap


class TestHonestyAboutTheData(unittest.TestCase):
    """The numbers are invented next to real tickers, so the page says so."""

    @classmethod
    def setUpClass(cls):
        cls.page = read(PAGE)

    def test_illustrative_marker_is_on_the_page(self):
        self.assertIn("Illustrative data", self.page)
        self.assertIn("invented for the demonstration", self.page)

    def test_no_claim_the_figures_came_from_filings(self):
        low = self.page.lower()
        for claim in ["sourced from", "as reported", "per the 10-k", "sec edgar"]:
            with self.subTest(claim=claim):
                self.assertNotIn(claim, low)

    def test_no_buy_or_sell_view(self):
        low = self.page.lower()
        for phrase in ["buy rating", "sell rating", "price target", "overweight",
                       "underweight", "we recommend", "strong buy"]:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, low)

    def test_screen_flag_is_framed_as_relative_valuation(self):
        self.assertIn("not a view on any security", self.page)


class TestWiredIntoTheSite(unittest.TestCase):
    def test_lumen_page_links_to_it(self):
        self.assertIn('href="comps/"', read(LUMEN))

    def test_it_links_back_to_lumen(self):
        self.assertIn('href="../"', read(PAGE))


if __name__ == "__main__":
    unittest.main()
