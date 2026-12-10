# Review checklist: Salesforce, Inc. (CRM)

This file is for the person checking brief.md. The tool collects and arranges public SEC data; it does not judge it. Nothing here or in the brief has been verified by a human yet.

## 1. What a human must verify

- [ ] Open each source URL in brief.md (Sources) and confirm it is the right company, form and period.
- [ ] Confirm the document pairing: the prior-year 10-Q must cover the same fiscal quarter as the latest 10-Q (report dates below).
- [ ] Spot-check at least the Key numbers against the face financial statements in the filing (not only the XBRL data).
- [ ] Confirm the 8-K used is the latest earnings release and that Exhibit 99.1 is the press release.
- [ ] Read the business-summary quotes in context: are they representative?
- [ ] Read Item 1A of both 10-Ks side by side for the paragraphs flagged as new/reworded/removed; the matching is a word-overlap heuristic.
- [ ] For each catalyst in catalysts.json, read the cited 8-K (or 10-K Item 1A) around the quoted sentence: the event type and score come from fixed keyword rules and can misread context (e.g. a CEO of a subsidiary or spin-off).
- [ ] Run `python3 check.py CRM` and confirm it passes.

| Role | Form | Filed | Period end | Accession |
|---|---|---|---|---|
| annual_latest | 10-K | 2026-03-02 | 2026-01-31 | 0001108524-26-000060 |
| annual_prior | 10-K | 2025-03-05 | 2025-01-31 | 0001108524-25-000006 |
| quarterly_latest | 10-Q | 2026-12-03 | 2026-10-31 | 0001108524-26-000260 |
| quarterly_prior_year | 10-Q | 2025-12-04 | 2025-10-31 | 0001108524-25-000238 |
| earnings_8k_index | 8-K | 2026-12-02 | 2026-12-02 | 0001108524-26-000258 |
| earnings_release | 8-K EX-99.1 | 2026-12-02 | 2026-12-02 | 0001108524-26-000258 |
| recent_8k_1 | 8-K | 2026-12-02 | 2026-12-02 | 0001108524-26-000258 |
| recent_8k_2 | 8-K | 2026-10-20 | 2026-10-20 | 0001193125-26-425881 |
| recent_8k_3 | 8-K | 2026-09-17 | 2026-09-16 | 0001108524-26-000210 |
| recent_8k_4 | 8-K | 2026-09-04 | 2026-09-02 | 0001108524-26-000197 |
| recent_8k_5 | 8-K | 2026-08-26 | 2026-08-26 | 0001108524-26-000187 |

## 2. Weak or missing evidence

- NOT FOUND: R60 Diluted EPS (release headline) (earnings_release): pattern not found: (?:(?:^|[.•·]\s*)Diluted|\b(?:[Qq]uarterly|GAAP)\s+[Dd]iluted) earnings per share (?:\(EPS\) )?(?:of|was|were) \$(\d+\.\d+)
- R59 Revenue (release headline) comes from a press release found by text pattern; it is unaudited and rounded. Confirm the snippet describes TOTAL company figures, not a segment: "Revenue of $11.6 billion, up 13% Y/Y and in CC, including $470 million Informatica contribution"
- Computed by this tool, not reported by the company (27 rows; formula in the CSV `formula` column, re-checked by check.py): R61, R62, R63, R64, R65, R66, R67, R68, R69, R70, R71, R72, R73, R74, R75, R76, R77, R78, R79, R80, R81, R82, R83, R84, R85, R86, R87.
- Risk-factor 'new / reworded / removed' labels come from a word-overlap heuristic (see risk_factor_changes.md); a reworded heading can appear as one new and one removed paragraph.
- Only a short fixed list of standard XBRL tags is read. A company using different tags (e.g. other revenue tags) will show 'not found' even if the number exists.
- Segment, product and geographic data is not extracted.
- Business-summary and risk-factor text extraction depends on finding 'Item 1' / 'Item 1A' headings in the HTML; unusual layouts can break it.

## 3. Consistency checks run by this tool

- Restatement check: 24 prior-year values were compared with the same values as reported in the latest filings' comparative columns; 0 differ.
- PERIOD LENGTH DIFFERS: Revenue fiscal year is 364 days vs 365 days a year earlier (R1 vs R12); growth rates are distorted (e.g. a 53-week year).
- R59 Revenue (release headline): matches filed figure R23 within rounding.
- Release-vs-filings revenue cross-check: not possible (missing value or periods differ).

## 4. Counterarguments and alternative readings

- A single-quarter year-on-year change can reflect product-launch timing, channel inventory or currency moves rather than a trend. Look at YTD and fiscal-year rows too.
- All figures are GAAP as tagged in XBRL. Management may emphasise different (non-GAAP) measures in the release; those are not extracted.
- Net income and EPS can move on one-off items (tax charges, legal settlements, investment gains). Read the income-tax and contingencies notes.
- Diluted EPS growth can exceed net income growth because of share buybacks; that is not operating improvement.
- Changed risk-factor wording is often legal or editorial. Equally, an unchanged risk factor does not mean the risk is unchanged.
- Balance-sheet values are single-day snapshots and can be seasonal.

## 5. Possibly stale assumptions

- Report generated 2026-12-10; filings fetched 2026-12-10T17:30:10+00:00.
- Latest 10-K: filed 2026-03-02 (283 days ago).
- Prior 10-K (for risk-factor comparison): filed 2025-03-05 (645 days ago).
- Latest 10-Q: filed 2026-12-03 (7 days ago).
- Comparable prior-year 10-Q (same quarter, one year earlier): filed 2025-12-04 (371 days ago).
- 8-K filing index page: filed 2026-12-02 (8 days ago).
- Latest earnings release (8-K Item 2.02, Exhibit 99.1): filed 2026-12-02 (8 days ago).
- Recent 8-K #1 (main document): filed 2026-12-02 (8 days ago).
- Recent 8-K #2 (main document): filed 2026-10-20 (51 days ago).
- Recent 8-K #3 (main document): filed 2026-09-17 (84 days ago).
- Recent 8-K #4 (main document): filed 2026-09-04 (97 days ago).
- Recent 8-K #5 (main document): filed 2026-08-26 (106 days ago).
- Shares outstanding is as of 2026-11-27 (R40); it changes with buybacks.
- Risk factors are as of the latest 10-K filing date; events since then are not reflected.
- SEC fair-access: the tool cannot verify that SEC_CONTACT_EMAIL held a real, monitored contact address at fetch time. Confirm before presenting.
- The ticker-to-CIK mapping is the SEC's current list; tickers can be reassigned.
- Filings made after 2026-12-03 that this tool did not read:
  - 2026-12-09 4
  - 2026-12-08 144

## 6. What this tool is not allowed to do

- Use any data source other than sec.gov (enforced in sec_client.py; tested in tests/test_canary.py).
- Use any firm, client or personal data.
- Give buy/sell/hold views, price targets, valuations or forecasts (check.py rejects such wording outside verbatim quotes).
- Fill a gap with a guess or estimate: missing items say 'not found'.
- Send data anywhere: the only network calls are GET requests to sec.gov.
- Write the SEC contact email into code or output files (it is read from the SEC_CONTACT_EMAIL environment variable at run time).
- Paraphrase or summarise filings with AI: the brief contains only verbatim quotes, CSV numbers and fixed template text.
- Treat a catalyst score as a rating or prediction: it is a fixed-rule triage ordering, and the coverage playbook is template text, not derived from the filing.

