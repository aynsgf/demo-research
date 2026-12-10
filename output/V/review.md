# Review checklist: VISA INC. (V)

This file is for the person checking brief.md. The tool collects and arranges public SEC data; it does not judge it. Nothing here or in the brief has been verified by a human yet.

## 1. What a human must verify

- [ ] Open each source URL in brief.md (Sources) and confirm it is the right company, form and period.
- [ ] Confirm the document pairing: the prior-year 10-Q must cover the same fiscal quarter as the latest 10-Q (report dates below).
- [ ] Spot-check at least the Key numbers against the face financial statements in the filing (not only the XBRL data).
- [ ] Confirm the 8-K used is the latest earnings release and that Exhibit 99.1 is the press release.
- [ ] Read the business-summary quotes in context: are they representative?
- [ ] Read Item 1A of both 10-Ks side by side for the paragraphs flagged as new/reworded/removed; the matching is a word-overlap heuristic.
- [ ] For each catalyst in catalysts.json, read the cited 8-K (or 10-K Item 1A) around the quoted sentence: the event type and score come from fixed keyword rules and can misread context (e.g. a CEO of a subsidiary or spin-off).
- [ ] Run `python3 check.py V` and confirm it passes.

| Role | Form | Filed | Period end | Accession |
|---|---|---|---|---|
| annual_latest | 10-K | 2026-11-05 | 2026-09-30 | 0001403161-26-000134 |
| annual_prior | 10-K | 2025-11-06 | 2025-09-30 | 0001403161-25-000089 |
| quarterly_latest | 10-Q | 2026-07-29 | 2026-06-30 | 0001403161-26-000104 |
| quarterly_prior_year | 10-Q | 2025-07-30 | 2025-06-30 | 0001403161-25-000052 |
| earnings_8k_index | 8-K | 2026-10-27 | 2026-10-27 | 0001403161-26-000126 |
| earnings_release | 8-K EX-99.1 | 2026-10-27 | 2026-10-27 | 0001403161-26-000126 |
| recent_8k_1 | 8-K | 2026-11-23 | 2026-11-18 | 0001403161-26-000143 |
| recent_8k_2 | 8-K | 2026-10-27 | 2026-10-27 | 0001403161-26-000126 |
| recent_8k_3 | 8-K | 2026-09-23 | 2026-09-18 | 0001403161-26-000121 |
| recent_8k_4 | 8-K | 2026-07-28 | 2026-07-28 | 0001403161-26-000103 |
| recent_8k_5 | 8-K | 2026-07-15 | 2026-07-14 | 0001403161-26-000096 |

## 2. Weak or missing evidence

- NOT FOUND: R2 Gross margin (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R3 Research and development expense (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R6 Diluted EPS (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R11 Shares outstanding (cover page) (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R13 Gross margin (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R14 Research and development expense (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R17 Diluted EPS (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R22 Shares outstanding (cover page) (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R25 Gross margin (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R26 Research and development expense (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R31 Diluted EPS (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R36 Shares outstanding (cover page) (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R39 Gross margin (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R40 Research and development expense (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R45 Diluted EPS (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R50 Shares outstanding (cover page) (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R52 Diluted EPS (release headline) (earnings_release): pattern not found: (?:(?:^|[.•·]\s*)Diluted|\b(?:[Qq]uarterly|GAAP)\s+[Dd]iluted) earnings per share (?:\(EPS\) )?(?:of|was|were) \$(\d+\.\d+)
- R51 Revenue (release headline) comes from a press release found by text pattern; it is unaudited and rounded. Confirm the snippet describes TOTAL company figures, not a segment: "We achieved record net revenue of $46 billion, up 15%, the strongest growth in over 15 years excluding the post-pandemic recovery and acquisitions."
- Computed by this tool, not reported by the company (18 rows; formula in the CSV `formula` column, re-checked by check.py): R53, R54, R55, R56, R57, R58, R59, R60, R61, R62, R63, R64, R65, R66, R67, R68, R69, R70.
- Risk-factor 'new / reworded / removed' labels come from a word-overlap heuristic (see risk_factor_changes.md); a reworded heading can appear as one new and one removed paragraph.
- Only a short fixed list of standard XBRL tags is read. A company using different tags (e.g. other revenue tags) will show 'not found' even if the number exists.
- Segment, product and geographic data is not extracted.
- Business-summary and risk-factor text extraction depends on finding 'Item 1' / 'Item 1A' headings in the HTML; unusual layouts can break it.

## 3. Consistency checks run by this tool

- Restatement check: 14 prior-year values were compared with the same values as reported in the latest filings' comparative columns; 0 differ.
- RELEASE MISMATCH: R51 Revenue (release headline) = 46 USD billions DOES NOT MATCH filed figure R70: may be a segment, a different period, or a non-GAAP/managed-basis figure. Treat the release figure as unverified.
- Release headline revenue (R51: 46 USD billions) vs implied final quarter from filings (R70: 12139000000 USD): DO NOT agree or cover different periods; investigate.

## 4. Counterarguments and alternative readings

- A single-quarter year-on-year change can reflect product-launch timing, channel inventory or currency moves rather than a trend. Look at YTD and fiscal-year rows too.
- All figures are GAAP as tagged in XBRL. Management may emphasise different (non-GAAP) measures in the release; those are not extracted.
- Net income and EPS can move on one-off items (tax charges, legal settlements, investment gains). Read the income-tax and contingencies notes.
- Diluted EPS growth can exceed net income growth because of share buybacks; that is not operating improvement.
- Changed risk-factor wording is often legal or editorial. Equally, an unchanged risk factor does not mean the risk is unchanged.
- Balance-sheet values are single-day snapshots and can be seasonal.

## 5. Possibly stale assumptions

- Report generated 2026-12-10; filings fetched 2026-12-10T17:31:36+00:00.
- Latest 10-K: filed 2026-11-05 (35 days ago).
- Prior 10-K (for risk-factor comparison): filed 2025-11-06 (399 days ago).
- Latest 10-Q: filed 2026-07-29 (134 days ago).
- Comparable prior-year 10-Q (same quarter, one year earlier): filed 2025-07-30 (498 days ago).
- 8-K filing index page: filed 2026-10-27 (44 days ago).
- Latest earnings release (8-K Item 2.02, Exhibit 99.1): filed 2026-10-27 (44 days ago).
- Recent 8-K #1 (main document): filed 2026-11-23 (17 days ago).
- Recent 8-K #2 (main document): filed 2026-10-27 (44 days ago).
- Recent 8-K #3 (main document): filed 2026-09-23 (78 days ago).
- Recent 8-K #4 (main document): filed 2026-07-28 (135 days ago).
- Recent 8-K #5 (main document): filed 2026-07-15 (148 days ago).
- Risk factors are as of the latest 10-K filing date; events since then are not reflected.
- The latest 10-Q (period ending 2026-06-30) is OLDER than the latest 10-K (period ending 2026-09-30). The 'latest quarter' comparison is therefore not the most recent quarter; the most recent quarter appears only in the unaudited earnings release and as an implied figure (fiscal year minus nine months).
- SEC fair-access: the tool cannot verify that SEC_CONTACT_EMAIL held a real, monitored contact address at fetch time. Confirm before presenting.
- The ticker-to-CIK mapping is the SEC's current list; tickers can be reassigned.
- Filings made after 2026-11-23 that this tool did not read:
  - 2026-12-09 DEFA14A
  - 2026-12-09 DEF 14A
  - 2026-12-09 ARS
  - 2026-12-07 4
  - 2026-12-04 4
  - 2026-12-03 144
  - 2026-12-02 4
  - 2026-12-01 144
  - 2026-11-25 4
  - 2026-11-24 144

## 6. What this tool is not allowed to do

- Use any data source other than sec.gov (enforced in sec_client.py; tested in tests/test_canary.py).
- Use any firm, client or personal data.
- Give buy/sell/hold views, price targets, valuations or forecasts (check.py rejects such wording outside verbatim quotes).
- Fill a gap with a guess or estimate: missing items say 'not found'.
- Send data anywhere: the only network calls are GET requests to sec.gov.
- Write the SEC contact email into code or output files (it is read from the SEC_CONTACT_EMAIL environment variable at run time).
- Paraphrase or summarise filings with AI: the brief contains only verbatim quotes, CSV numbers and fixed template text.
- Treat a catalyst score as a rating or prediction: it is a fixed-rule triage ordering, and the coverage playbook is template text, not derived from the filing.

