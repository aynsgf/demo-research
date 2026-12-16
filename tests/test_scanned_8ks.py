"""check.py must reject a tampered "8-Ks scanned" list.

The list says which filings were looked at. The signals are each checked
against the filing they quote, but a signal can only be wrong about a filing
that is listed at all -- so if this list can be edited without anything
noticing, the coverage claim on the brief and the site is worth nothing.

These tests take a real company's output, break the list one way at a time in
memory, and assert that check_scanned writes a failure. They need no network:
everything is read from output/ and cache/, which the pipeline already wrote.
"""
import ast
import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import check  # noqa: E402

TICKER = "AAPL"


def load():
    out = os.path.join(ROOT, "output", TICKER)
    with open(os.path.join(out, "manifest.json")) as fh:
        man = json.load(fh)
    with open(os.path.join(out, "catalysts.json")) as fh:
        cat = json.load(fh)
    return cat, man


@unittest.skipUnless(
    os.path.exists(os.path.join(ROOT, "output", TICKER, "catalysts.json")),
    "needs output/%s from a pipeline run" % TICKER,
)
class ScannedListIsVerified(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat, cls.man = load()

    def run_check(self, mutate=None, mutate_manifest=None):
        """Run check_scanned over a copy, returning the failures it raised."""
        cat, man = copy.deepcopy(self.cat), copy.deepcopy(self.man)
        if mutate:
            mutate(cat)
        if mutate_manifest:
            mutate_manifest(man)
        before = len(check.failures)
        check.check_scanned(cat, man)
        raised = check.failures[before:]
        del check.failures[before:]           # leave the module as we found it
        return raised

    # ---------------------------------------------------------------- control
    def test_the_real_list_passes(self):
        self.assertEqual(self.run_check(), [])

    # ------------------------------------------- edits to catalysts.json alone
    def test_rejects_a_changed_filing_date(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][1].update(filing_date="2026-11-09")))

    def test_rejects_a_changed_item_list(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][1].update(items="2.02,8.01,9.01")))

    def test_rejects_a_changed_accession(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][0].update(accession="0000000000-00-000000")))

    def test_rejects_a_url_for_a_different_filing(self):
        other = self.cat["scanned_8ks"][1]["url"]
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][0].update(url=other)))

    def test_rejects_a_url_off_sec_gov(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][0].update(url="https://example.com/8k.htm")))

    def test_rejects_a_changed_form(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"][0].update(form="10-K")))

    def test_rejects_a_dropped_filing(self):
        self.assertTrue(self.run_check(lambda c: c["scanned_8ks"].pop(2)))

    def test_rejects_an_invented_filing(self):
        self.assertTrue(self.run_check(
            lambda c: c["scanned_8ks"].append(dict(c["scanned_8ks"][0], role="recent_8k_6"))))

    def test_rejects_a_missing_list(self):
        self.assertTrue(self.run_check(lambda c: c.pop("scanned_8ks")))

    # -------------------------- the same lie told in the manifest AS WELL, so
    # that the two pipeline files agree with each other and only the cached
    # EDGAR filing history can tell they are wrong
    def _in_both(self, role, field, value):
        def cat_side(c):
            for x in c["scanned_8ks"]:
                if x["role"] == role:
                    x[field] = value

        def man_side(m):
            for d in m["documents"]:
                if d["role"] == role:
                    d[field] = value
        return self.run_check(cat_side, man_side)

    def test_rejects_a_date_changed_in_both_files(self):
        self.assertTrue(self._in_both("recent_8k_2", "filing_date", "2026-11-09"))

    def test_rejects_items_hidden_in_both_files(self):
        self.assertTrue(self._in_both("recent_8k_3", "items", "9.01"))

    def test_rejects_a_form_changed_in_both_files(self):
        self.assertTrue(self._in_both("recent_8k_1", "form", "10-Q"))

    def test_rejects_a_recent_8k_quietly_skipped(self):
        """Drop the newest filing from both files and renumber, as a pipeline
        that silently ignored an awkward 8-K would."""
        def cat_side(c):
            rest = c["scanned_8ks"][1:]
            for i, x in enumerate(rest):
                x["role"] = "recent_8k_%d" % (i + 1)
            c["scanned_8ks"] = rest

        def man_side(m):
            recents = [d for d in m["documents"] if d["role"].startswith("recent_8k_")]
            m["documents"] = [d for d in m["documents"] if d is not recents[0]]
            for i, d in enumerate(d for d in m["documents"] if d["role"].startswith("recent_8k_")):
                d["role"] = "recent_8k_%d" % (i + 1)
        self.assertTrue(self.run_check(cat_side, man_side))

    def test_rejects_the_same_filing_listed_twice(self):
        def cat_side(c):
            c["scanned_8ks"][2] = dict(c["scanned_8ks"][1], role="recent_8k_3")

        def man_side(m):
            src = [d for d in m["documents"] if d["role"] == "recent_8k_2"][0]
            for i, d in enumerate(m["documents"]):
                if d["role"] == "recent_8k_3":
                    m["documents"][i] = dict(src, role="recent_8k_3")
        self.assertTrue(self.run_check(cat_side, man_side))


class TheCheckIsIndependent(unittest.TestCase):
    """check.py must not learn the answer from the code it is checking."""

    def test_check_does_not_import_the_pipeline_modules(self):
        """Read the real import statements, not the prose: check.py's own
        docstring contains the words "import brief" while saying it does
        not, which a substring search would fall for."""
        with open(os.path.join(ROOT, "check.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        for mod in ("catalysts", "brief", "extract", "fetch", "review"):
            with self.subTest(module=mod):
                self.assertNotIn(mod, imported)

    def test_the_expected_count_is_stated_not_imported(self):
        self.assertEqual(check.RECENT_8K_EXPECTED, 5)


if __name__ == "__main__":
    unittest.main()
