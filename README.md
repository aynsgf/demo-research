# demo-research: traceable company brief from SEC EDGAR

Give it a US ticker. It downloads the company's recent filings from the
SEC's free public EDGAR system, pulls out key numbers, and writes a short
research brief in which **every number and quote can be traced back to the
exact filing it came from**. A checker script proves that.

This is a demo for review, not a research product: it gives no investment
views and does not guess. Anything it cannot find is written as `not found`.

## What it uses

- **Data:** only `sec.gov` (EDGAR). No other websites, no firm, client or
  personal data. This is enforced in code (`sec_client.py`) and tested
  (`tests/test_canary.py`).
- **Software:** the pipeline is Python 3.10+ standard library only. The
  optional dashboard needs `requirements.txt` (Streamlit, Plotly, pandas).
- **SEC fair-access rules:** every request sends a User-Agent containing a
  contact email read from the `SEC_CONTACT_EMAIL` environment variable
  (never stored in code or output), and requests are spaced at least 0.5 s
  apart (max 2/second; the SEC limit is 10/second).

## How to run

```bash
export SEC_CONTACT_EMAIL="you@example.com"   # your own contact email
python3 run_all.py AAPL                      # fetch -> extract -> brief -> catalysts -> review -> check
python3 -m unittest discover -s tests -v     # canary test (no network needed)
```

Only `fetch.py` uses the network. Everything after it works from the cache,
so you can re-run `extract.py`, `brief.py`, `catalysts.py`, `review.py` and `check.py`
without the email and without internet.

## The steps and their files

| Step | Script | Writes |
|---|---|---|
| 1. Download filings | `fetch.py` | `cache/` (raw files, not committed), `logs/retrieval_log.csv` (URL, form, filing date, retrieval time), `output/<T>/manifest.json` |
| 2. Extract numbers | `extract.py` | `output/<T>/financials.csv` |
| 3. Write brief | `brief.py` | `output/<T>/brief.md`, `output/<T>/risk_factor_changes.md` / `.json` |
| 3b. Event catalysts | `catalysts.py` | `output/<T>/catalysts.json` |
| 4. Review checklist | `review.py` | `output/<T>/review.md` |
| 5. Traceability check | `check.py` | `output/<T>/check_report.md`; exit code 1 on any failure |
| 6. Static one-page site | `build_site.py` | `docs/index.html`, a snapshot of every company's output in one file (runs once, after all companies) |

Documents fetched: latest 10-K, prior 10-K (for the risk-factor comparison),
latest 10-Q, the 10-Q for the same quarter a year earlier, the latest 8-K
with Item 2.02 and its Exhibit 99.1 (earnings release), the main document
of each of the 5 most recent 8-Ks, and the SEC's XBRL "company facts" file.

## Event catalysts and coverage playbook (`catalysts.py`)

A fixed-rule scan, no AI and no guessing. Sources: the 5 most recent 8-Ks
(item numbers as EDGAR lists them; evidence = one verbatim sentence from the
8-K's main document) and the Item 1A comparison from `brief.py`.

| Signal | Score |
|---|---|
| Item 5.02: departure word (resign, depart, terminate, step down) + CEO/CFO/COO in one sentence | 8 |
| Item 5.02: director leaves the board; retirement; appointment / election | 5 |
| Item 5.02: none of the above (e.g. other officers, pay terms) | 3 |
| Item 5.02 where the CEO/CFO/COO title belongs to a subsidiary, spin-off, segment or other entity ("CEO of PT", "CEO of Honeywell Aerospace") | 8 → 5, 5 → 3 |
| Item 1.01 material agreement / Item 2.01 completed acquisition or disposition | 9 |
| Item 2.03 new direct financial obligation | 7 |
| Item 4.02 non-reliance (restatement) | 10 |
| Item 4.01 with dismissal, resignation, "declined to stand for re-election" or a disagreement that is not negated | 10 |
| Item 4.01 otherwise (routine auditor change) | 4 |
| Item 1A: 5+ genuinely new paragraphs (labelled new, word overlap under 0.25 with every prior-year paragraph, 25+ words) | 6 |

Pay-condition wording ("upon termination of employment", "severance",
"change in control") does not count as a departure. A bare title, or one
"of the Company" or of the registrant's own name, counts as the parent's;
each 5.02 signal records its `scope` (`parent_c_suite`,
`subsidiary_or_spinoff`, `board`). The composite score is the highest single
signal score on the 0-10 scale (0 if none), shown as "X / 10". Signals from the
same filing date whose quotes are the same or nearly the same (one inside the
other, or similarity of 0.9 or more) are merged into the highest-scoring one,
with the others listed under `also`. Each signal carries fixed research
follow-ups (a topic and 2-3 neutral steps such as "Note the appointee, role and
effective date") chosen by event type: template text, not derived from the
filing. Scores are a triage ordering, not a rating, an investment view
or a prediction; they can misread context, so each signal shows its quote
and link.

`check.py` verifies every catalyst quote word-for-word against the cached
filing, every item number against the cached EDGAR history, that every
tracked item in the recent 8-Ks produced a signal, re-derives every
score with its own copy of the rules, checks that no same-date near-duplicate
quotes were left unmerged, and that the composite is the highest score on the
0-10 scale. `tests/test_catalyst_rules.py`
checks both copies against the same sample sentences.

It also verifies the **"8-Ks scanned" list** itself, which is the coverage
claim the brief and the site both print. The signals are each checked against
the filing they quote, but a signal can only be wrong about a filing that is
listed at all, so the list is where a gap would hide. Every row must match the
manifest field for field; every form, filing date and item list is then
confirmed against the cached EDGAR filing history, so the same lie written
into both pipeline files is still caught; the filings must be the most recent
8-Ks with none skipped and none listed twice; and each URL must contain the
accession beside it. `tests/test_scanned_8ks.py` breaks the list fifteen ways
and asserts each one is rejected.

## How traceability works

- **CSV rows** (`financials.csv`): every row has value, units, period,
  form, accession number, source URL and evidence:
  - `xbrl`: the number comes from the SEC's XBRL data (`xbrl_tag`), and
    `snippet` holds the exact tagged element copied from the filing
    document itself, so the number is confirmed in two places.
  - `text_snippet`: the number comes from a sentence in the earnings
    release; `snippet` is that sentence, word for word.
  - `computed`: arithmetic on other rows (e.g. `pct_change(R5,R16)`).
  - `not_found`: nothing reliable was found.
- **Brief** (`brief.md`): contains only verbatim quotes (lines starting
  `>`), numbers from the CSV, and fixed template text. Each line cites
  `[R#]` (a CSV row) and/or `[S#]` (a source document listed at the end).
  No AI wrote or paraphrased it.
- **`check.py` fails if:**
  - a number in the brief does not match a CSV row cited on the same line;
  - a date in the brief does not match a cited row or source;
  - a quote is not found word for word in its cited source file;
  - a CSV snippet is not in its source file, an XBRL value is not in the
    SEC data file, or a computed row does not recompute;
  - a factual line has no citation, or a citation points nowhere;
  - the brief uses investment-view words (buy, sell, price target, ...)
    outside verbatim quotes;
  - a source is missing from the retrieval log or cache;
  - the "8-Ks scanned" list does not match the manifest, disagrees with the
    cached EDGAR filing history about any form, date or item number, skips
    a more recent 8-K, lists the same filing twice, or carries a URL that
    does not belong to the accession beside it;
  - the contact email appears in any file (when the variable is set).

## Limits (also listed in each review.md)

- Only a fixed list of standard XBRL tags is read; segment data is not.
- Risk-factor "new/reworded" detection is a word-overlap heuristic.
- The earnings release is unaudited; its numbers are found by text pattern.
- Prior-year numbers are as originally filed; restatements are flagged in
  review.md but not substituted.
- Nothing has been verified by a human until someone works through review.md.

## Daily multi-company run (50 companies)

```bash
export SEC_CONTACT_EMAIL="you@example.com"
python3 run_all.py --all            # every ticker in tickers.txt
python3 run_all.py JPM XOM          # just these
python3 run_all.py --all --force    # re-download even if nothing new was filed
python3 run_all.py --all --rebuild  # regenerate outputs without re-downloading
```

- `tickers.txt`: 50 large US companies that file 10-K/10-Q (no 20-F foreign
  filers), grouped by sector.
- **Polite to the SEC:** per company, only the filing-history JSON is
  re-downloaded each day. If the selected filings' accession numbers match
  the last manifest and their cached files exist, nothing else is fetched.
  Very active filers (big banks) push older 10-Ks out of EDGAR's "recent"
  list; the tool then reads only the older history pages whose date range
  should contain the missing filing (max 6, cached for 7 days).
- Briefs are regenerated only when filings change, outputs are missing, or
  the pipeline code changed. `output/status.json` records per company: last
  checked, last changed, latest relevant filing date and check.py result.
- One company failing never stops the batch; it is recorded in status.json.

### Scheduled GitHub Actions run

`.github/workflows/daily_update.yml` runs weekdays at 11:00 UTC (6:00 AM New
York in winter, 7:00 AM in summer) and on demand (Actions tab -> "Daily SEC
update" -> Run workflow). It:

1. runs the canary test,
2. runs `run_all.py --all` with `SEC_CONTACT_EMAIL` from the repository secret,
3. commits `output/` and `logs/` back to `main`,
4. fails (red X) if any company did not pass check.py, after committing.

Setup: add the secret under Settings -> Secrets and variables -> Actions ->
New repository secret, name `SEC_CONTACT_EMAIL`. GitHub only runs schedules
for workflows on the default branch, so this file must be merged to `main`.
Raw SEC downloads live in the Actions cache (`cache/` is not committed: about
1 GB for 50 companies), so `check.py` can be re-run in Actions or locally
after `fetch.py`, but not straight from a fresh clone.

## Dashboard (app.py) — "LUMEN"

```bash
pip install -r requirements.txt     # dashboard only; the pipeline needs nothing
streamlit run app.py
```

Read-only view of `output/`: sector filter and searchable company picker,
filing metadata, KPI cards with year-on-year change, Plotly charts, the brief
with expandable `[R#]`/`[S#]` citation badges (exact source URL and snippet),
the searchable financials table with XBRL tags and inline snippets, Item 1A
risk-factor diffs (new / reworded with word-level highlighting / removed),
and the IB Catalysts & Playbook tab (composite score, one card per quoted
sentence with its verbatim quote, `[C#]` source link(s) and the fixed coverage
playbook; a sentence that triggers two items, such as 1.01 and 2.01, is shown
once with both labels).
review.md is still written to `output/` but is not shown in the dashboard;
if check.py fails for a company, its failures appear above the tabs. It makes no network requests;
Streamlit usage statistics are switched off in `.streamlit/config.toml`, and
the canary test enforces both.

The dashboard uses a monochrome terminal theme (black canvas, a stepped
staircase of panel greys, hairline rules, no colour), following the reference
images the owner picked: a framed masthead plate with a MEASURE / ANALYZE /
IMPLEMENT / VERIFY rail, an oversized width-expanded ticker, and wide-tracked
uppercase labels. Charts are deliberately colourless: each pair of series is an
ordered light-to-dark pair, always labelled in the legend, so nothing on the
page is read from hue alone. The chrome object and the contour mesh beside the
ticker are ornament drawn in code (inline SVG, fixed geometry, no image files
and no external URLs), identical for every company: they are not derived from
any filing, and every figure on the page still carries its `[R#]` id. Its fonts
(Archivo variable-width for headings, Space Grotesk for body, JetBrains Mono for
figures and code) are self-hosted from `static/fonts/` (copied from the
@fontsource packages, SIL Open Font License; licence files alongside) and
served through Streamlit static serving, so the browser does not contact a
font CDN. The "Item 1A Delta" label describes a word-overlap comparison
(see `brief.py`), not an AI model.

## Static one-page site (`docs/index.html`, built by `build_site.py`)

`docs/index.html` is a single self-contained page for showing the work without
running Streamlit: open the file in a browser, no server and no Python needed.
It carries a snapshot of all fifty companies (the index, the KPI cards and
audit table, the catalyst cards with their exact quotes, and the Item 1A diff
counts) embedded in the file itself, so it also works offline. Every figure
keeps its `R#` / `C#` badge, and each badge links to the filing it was read
from on sec.gov; where the pipeline wrote "not found", the page says so rather
than filling the gap. The hero is a WebGL water surface that ripples under the
cursor, drawn in code with no image files.

    python3 build_site.py            rebuild docs/index.html from output/
    python3 build_site.py --check    exit 1 if the page is out of date

`build_site.py` reads only files the pipeline already wrote plus
`site/template.html`, which holds the page with a `__LUMEN_DATA__`
placeholder; it makes no network request and never reads the contact email.
The page is written to `docs/`, the folder GitHub Pages can serve from. That
is a path, not a switch: the page is only reachable on the web once Pages is
turned on under Settings -> Pages, and doing that makes it public to anyone
with the link.
The daily GitHub Actions run rebuilds the page after `run_all.py` and commits
it alongside `output/` and `logs/`, so the committed page always matches the
committed data. `tests/test_build_site.py` checks that the generated page
covers every company with output, keeps scores on the 0-10 scale, says
"not found" where a risk comparison could not be made, and links to no host
other than sec.gov and the font CDN.

It is a snapshot, not a live view: it is only as current as the last daily
run, and `app.py` remains the view that reads `output/` directly. Unlike the
dashboard it loads its two display fonts from cdn.jsdelivr.net, so a browser
opening it does contact that CDN; it sends nothing, and the only other
addresses in the page are sec.gov links.

## CompsCluster (`docs/comps/index.html`) — the site's second project

A standalone single-file app that implements **K-Means clustering from
scratch** and applies it to a comparable companies analysis. It shares the
`docs/` site with the LUMEN page and is linked from its nav and footer, but
it is a separate piece of work: no build step, no pipeline, nothing shared
with the SEC code.

Open `docs/comps/index.html` in a browser, or follow the CompsCluster link
on the LUMEN page.

**The data in it is invented.** The tickers and company names are real; every
revenue growth, EBITDA margin, EV/EBITDA multiple and market cap is made up
for the demonstration. EV/EBITDA needs an enterprise value, which needs a
share price, and this repository deliberately contacts nothing but sec.gov —
so those figures could not have come from the pipeline. The page carries an
"illustrative data" marker in its header and says so again in the panel, and
`tests/test_comps_site.py` fails if either disappears.

What is implemented by hand, with no library of any kind:

| Piece | Where |
|---|---|
| Z-score standardization | `columnStats`, `standardize` |
| Euclidean (L2) and Manhattan (L1) distance | `distance` |
| K-Means++ seeding | `seedPlusPlus` |
| Random seeding (Fisher-Yates) | `seedRandom` |
| Assignment step | `assignAll` |
| Update step — mean under L2, component median under L1 | `updateCentroids` |
| WCSS / inertia | `wcss` |
| Full run for the elbow chart | `runToConvergence` |
| Voronoi decision regions | `drawRegions`, by direct evaluation per pixel |

Two things worth knowing about the implementation:

* **Under Manhattan it is really k-medians.** The centre that minimises L1
  cost is the component-wise median, not the mean. Using the mean with L1
  would break the guarantee that the cost falls on every pass, so the update
  step switches with the metric and the panel says which rule is in force.
* **The decision regions are evaluated, not constructed.** Manhattan Voronoi
  cells are not polygons, so the regions are drawn by asking, for each pixel
  of a reduced-resolution buffer, which centroid is nearest — which stays
  correct under either metric.

The controls exist to make the maths visible: turn standardization off on the
market-cap axes and the regions collapse into vertical stripes, because one
column measured in hundreds of billions decides every distance. The
diagnostics tab shows WCSS falling monotonically, an elbow chart over k = 1
to 6, and how far the current seed landed from the best start found at that
k — k-means only ever reaches a local optimum.

Checked by `tests/test_comps_site.py`: the page is self-contained, no
clustering library appears in it, every from-scratch function is present, the
dataset is 40 companies across 4 sectors in sensible ranges, the illustrative
marker is there, no buy or sell language is, and the two pages link to each
other.

## About the committed outputs

The outputs committed on this branch were fetched with a **placeholder**
contact (`@example.com`) in `SEC_CONTACT_EMAIL`. The SEC asks for a real
contact; the scheduled workflow uses the repository secret and, starting
from an empty Actions cache, re-downloads everything with it on its first run.
