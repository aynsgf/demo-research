# Review checklist: BANK OF AMERICA CORP /DE/ (BAC)

This file is for the person checking brief.md. The tool collects and arranges public SEC data; it does not judge it. Nothing here or in the brief has been verified by a human yet.

## 1. What a human must verify

- [ ] Open each source URL in brief.md (Sources) and confirm it is the right company, form and period.
- [ ] Confirm the document pairing: the prior-year 10-Q must cover the same fiscal quarter as the latest 10-Q (report dates below).
- [ ] Spot-check at least the Key numbers against the face financial statements in the filing (not only the XBRL data).
- [ ] Confirm the 8-K used is the latest earnings release and that Exhibit 99.1 is the press release.
- [ ] Read the business-summary quotes in context: are they representative?
- [ ] Read Item 1A of both 10-Ks side by side for the paragraphs flagged as new/reworded/removed; the matching is a word-overlap heuristic.
- [ ] For each catalyst in catalysts.json, read the cited 8-K (or 10-K Item 1A) around the quoted sentence: the event type and score come from fixed keyword rules and can misread context (e.g. a CEO of a subsidiary or spin-off).
- [ ] Run `python3 check.py BAC` and confirm it passes.

| Role | Form | Filed | Period end | Accession |
|---|---|---|---|---|
| annual_latest | 10-K | 2026-02-25 | 2025-12-31 | 0000070858-26-000157 |
| annual_prior | 10-K | 2025-02-25 | 2024-12-31 | 0000070858-25-000139 |
| quarterly_latest | 10-Q | 2026-10-30 | 2026-09-30 | 0000070858-26-000548 |
| quarterly_prior_year | 10-Q | 2025-10-31 | 2025-09-30 | 0000070858-25-000405 |
| earnings_8k_index | 8-K | 2026-10-14 | 2026-10-14 | 0000070858-26-000481 |
| earnings_release | 8-K EX-99.1 | 2026-10-14 | 2026-10-14 | 0000070858-26-000481 |
| recent_8k_1 | 8-K | 2026-11-20 | 2026-11-19 | 0000070858-26-000608 |
| recent_8k_2 | 8-K | 2026-10-23 | 2026-10-23 | 0001193125-26-430566 |
| recent_8k_3 | 8-K | 2026-10-21 | 2026-10-21 | 0000070858-26-000494 |
| recent_8k_4 | 8-K | 2026-10-14 | 2026-10-14 | 0000070858-26-000481 |
| recent_8k_5 | 8-K | 2026-07-24 | 2026-07-23 | 0000070858-26-000364 |

## 2. Weak or missing evidence

- NOT FOUND: R2 Gross margin (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R3 Research and development expense (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R4 Operating income (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R8 Cash and cash equivalents (annual_latest): no fact for this filing's own period under these tags
- NOT FOUND: R13 Gross margin (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R14 Research and development expense (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R15 Operating income (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R19 Cash and cash equivalents (annual_prior): no fact for this filing's own period under these tags
- NOT FOUND: R25 Gross margin (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R26 Research and development expense (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R27 Operating income (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R33 Cash and cash equivalents (quarterly_latest): no fact for this filing's own period under these tags
- NOT FOUND: R39 Gross margin (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R40 Research and development expense (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R41 Operating income (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R47 Cash and cash equivalents (quarterly_prior_year): no fact for this filing's own period under these tags
- NOT FOUND: R52 Diluted EPS (release headline) (earnings_release): pattern not found: (?:(?:^|[.•·]\s*)Diluted|\b(?:[Qq]uarterly|GAAP)\s+[Dd]iluted) earnings per share (?:\(EPS\) )?(?:of|was|were) \$(\d+\.\d+)
- R51 Revenue (release headline) comes from a press release found by text pattern; it is unaudited and rounded. Confirm the snippet describes TOTAL company figures, not a segment: "Revenue of $11.6 billion, up 4%"
- Computed by this tool, not reported by the company (15 rows; formula in the CSV `formula` column, re-checked by check.py): R53, R54, R55, R56, R57, R58, R59, R60, R61, R62, R63, R64, R65, R66, R67.
- Risk-factor 'new / reworded / removed' labels come from a word-overlap heuristic (see risk_factor_changes.md); a reworded heading can appear as one new and one removed paragraph.
- Only a short fixed list of standard XBRL tags is read. A company using different tags (e.g. other revenue tags) will show 'not found' even if the number exists.
- Segment, product and geographic data is not extracted.
- Business-summary and risk-factor text extraction depends on finding 'Item 1' / 'Item 1A' headings in the HTML; unusual layouts can break it.

## 3. Consistency checks run by this tool

- POSSIBLE RESTATEMENT: Revenue for 2025-07-01–2025-09-30 was 28088000000 as originally filed (R37), but the quarterly_latest filing reports 29040000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Revenue for 2025-01-01–2025-09-30 was 81917000000 as originally filed (R38), but the quarterly_latest filing reports 84730000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Net income for 2025-07-01–2025-09-30 was 8469000000 as originally filed (R42), but the quarterly_latest filing reports 8332000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Net income for 2025-01-01–2025-09-30 was 22981000000 as originally filed (R43), but the quarterly_latest filing reports 22862000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Diluted EPS for 2025-07-01–2025-09-30 was 1.06 as originally filed (R44), but the quarterly_latest filing reports 1.04 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Diluted EPS for 2025-01-01–2025-09-30 was 2.85 as originally filed (R45), but the quarterly_latest filing reports 2.84 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Total assets for –2025-09-30 was 3403716000000 as originally filed (R48), but the quarterly_latest filing reports 3403149000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Revenue for 2024-01-01–2024-12-31 was 101887000000 as originally filed (R12), but the annual_latest filing reports 105856000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Net income for 2024-01-01–2024-12-31 was 27132000000 as originally filed (R16), but the annual_latest filing reports 26973000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Diluted EPS for 2024-01-01–2024-12-31 was 3.21 as originally filed (R17), but the annual_latest filing reports 3.19 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Total assets for –2024-12-31 was 3261519000000 as originally filed (R20), but the annual_latest filing reports 3261299000000 as its comparative. The brief's change figures use the as-originally-filed value.
- POSSIBLE RESTATEMENT: Total liabilities for –2024-12-31 was 2965960000000 as originally filed (R21), but the annual_latest filing reports 2967336000000 as its comparative. The brief's change figures use the as-originally-filed value.
- Restatement check: 14 prior-year values were compared with the same values as reported in the latest filings' comparative columns; 12 differ.
- PERIOD LENGTH DIFFERS: Revenue fiscal year is 364 days vs 365 days a year earlier (R1 vs R12); growth rates are distorted (e.g. a 53-week year).
- RELEASE MISMATCH: R51 Revenue (release headline) = 11.6 USD billions DOES NOT MATCH filed figure R23: may be a segment, a different period, or a non-GAAP/managed-basis figure. Treat the release figure as unverified.
- Release-vs-filings revenue cross-check: not possible (missing value or periods differ).

## 4. Counterarguments and alternative readings

- A single-quarter year-on-year change can reflect product-launch timing, channel inventory or currency moves rather than a trend. Look at YTD and fiscal-year rows too.
- All figures are GAAP as tagged in XBRL. Management may emphasise different (non-GAAP) measures in the release; those are not extracted.
- Net income and EPS can move on one-off items (tax charges, legal settlements, investment gains). Read the income-tax and contingencies notes.
- Diluted EPS growth can exceed net income growth because of share buybacks; that is not operating improvement.
- Changed risk-factor wording is often legal or editorial. Equally, an unchanged risk factor does not mean the risk is unchanged.
- Balance-sheet values are single-day snapshots and can be seasonal.

## 5. Possibly stale assumptions

- Report generated 2026-12-10; filings fetched 2026-12-10T17:31:02+00:00.
- Latest 10-K: filed 2026-02-25 (288 days ago).
- Prior 10-K (for risk-factor comparison): filed 2025-02-25 (653 days ago).
- Latest 10-Q: filed 2026-10-30 (41 days ago).
- Comparable prior-year 10-Q (same quarter, one year earlier): filed 2025-10-31 (405 days ago).
- 8-K filing index page: filed 2026-10-14 (57 days ago).
- Latest earnings release (8-K Item 2.02, Exhibit 99.1): filed 2026-10-14 (57 days ago).
- Recent 8-K #1 (main document): filed 2026-11-20 (20 days ago).
- Recent 8-K #2 (main document): filed 2026-10-23 (48 days ago).
- Recent 8-K #3 (main document): filed 2026-10-21 (50 days ago).
- Recent 8-K #4 (main document): filed 2026-10-14 (57 days ago).
- Recent 8-K #5 (main document): filed 2026-07-24 (139 days ago).
- Shares outstanding is as of 2026-10-29 (R36); it changes with buybacks.
- Risk factors are as of the latest 10-K filing date; events since then are not reflected.
- SEC fair-access: the tool cannot verify that SEC_CONTACT_EMAIL held a real, monitored contact address at fetch time. Confirm before presenting.
- The ticker-to-CIK mapping is the SEC's current list; tickers can be reassigned.
- Filings made after 2026-11-20 that this tool did not read:
  - 2026-12-10 FWP
  - 2026-12-10 424B2
  - 2026-12-09 424B2
  - 2026-12-08 FWP
  - 2026-12-08 424B2
  - 2026-12-08 4/A
  - 2026-12-08 4
  - 2026-12-07 SCHEDULE 13G/A
  - 2026-12-07 FWP
  - 2026-12-07 424B2
  - 2026-12-04 FWP
  - 2026-12-04 424B2
  - 2026-12-03 FWP
  - 2026-12-03 424B2
  - 2026-12-03 4

## 6. What this tool is not allowed to do

- Use any data source other than sec.gov (enforced in sec_client.py; tested in tests/test_canary.py).
- Use any firm, client or personal data.
- Give buy/sell/hold views, price targets, valuations or forecasts (check.py rejects such wording outside verbatim quotes).
- Fill a gap with a guess or estimate: missing items say 'not found'.
- Send data anywhere: the only network calls are GET requests to sec.gov.
- Write the SEC contact email into code or output files (it is read from the SEC_CONTACT_EMAIL environment variable at run time).
- Paraphrase or summarise filings with AI: the brief contains only verbatim quotes, CSV numbers and fixed template text.
- Treat a catalyst score as a rating or prediction: it is a fixed-rule triage ordering, and the coverage playbook is template text, not derived from the filing.

