"""Step 4: write output/<TICKER>/review.md, the human-review checklist.

Mixes fixed guidance with data-specific findings (missing values,
restatements, period-length mismatches, staleness). It is meant to be
read by a person before anyone relies on brief.md.
"""
import csv
import json
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal

from common import NOT_FOUND, load_manifest, out_dir, read_cached

FIN_PAIRS = [("quarterly_latest", "quarterly_prior_year"), ("annual_latest", "annual_prior")]


def main(ticker):
    ticker = ticker.upper()
    man = load_manifest(ticker)
    docs = {d["role"]: d for d in man["documents"]}
    with open(os.path.join(out_dir(ticker), "financials.csv")) as f:
        rows = list(csv.DictReader(f))
    cf = json.loads(read_cached(docs["xbrl_companyfacts"]["cache_file"]))
    sub = json.loads(read_cached(docs["submissions"]["cache_file"]))
    today = datetime.now(timezone.utc).date()

    L = [f"# Review checklist: {man['company']} ({ticker})", "",
         "This file is for the person checking brief.md. The tool collects and "
         "arranges public SEC data; it does not judge it. Nothing here or in the "
         "brief has been verified by a human yet.", ""]

    # 1 -------------------------------------------------------------------
    L += ["## 1. What a human must verify", "",
          "- [ ] Open each source URL in brief.md (Sources) and confirm it is the "
          "right company, form and period.",
          "- [ ] Confirm the document pairing: the prior-year 10-Q must cover the same "
          "fiscal quarter as the latest 10-Q (report dates below).",
          "- [ ] Spot-check at least the Key numbers against the face financial "
          "statements in the filing (not only the XBRL data).",
          "- [ ] Confirm the 8-K used is the latest earnings release and that "
          "Exhibit 99.1 is the press release.",
          "- [ ] Read the business-summary quotes in context: are they representative?",
          "- [ ] Read Item 1A of both 10-Ks side by side for the paragraphs flagged as "
          "new/reworded/removed; the matching is a word-overlap heuristic.",
          "- [ ] For each catalyst in catalysts.json, read the cited 8-K (or 10-K Item 1A) "
          "around the quoted sentence: the event type and score come from fixed keyword rules "
          "and can misread context (e.g. a CEO of a subsidiary or spin-off).",
          "- [ ] Run `python3 check.py " + ticker + "` and confirm it passes.", ""]
    L.append("| Role | Form | Filed | Period end | Accession |")
    L.append("|---|---|---|---|---|")
    for d in man["documents"]:
        if d.get("accession"):
            L.append(f"| {d['role']} | {d['form']} | {d['filing_date']} | {d['report_date']} | {d['accession']} |")
    L.append("")

    # 2 -------------------------------------------------------------------
    L += ["## 2. Weak or missing evidence", ""]
    nf = [r for r in rows if r["value"] == NOT_FOUND]
    nosnip = [r for r in rows if r["evidence_type"] == "xbrl" and not r["snippet"]]
    for r in nf:
        L.append(f"- NOT FOUND: {r['row_id']} {r['metric']} ({r['source_role']}): {r['note']}")
    if not nf:
        L.append("- No 'not found' values among the metrics this tool looks for.")
    for r in nosnip:
        L.append(f"- XBRL value without a matching inline element in the filing document: "
                 f"{r['row_id']} {r['metric']} ({r['source_role']}). Weaker evidence: rests on the "
                 "SEC XBRL API only.")
    for r in rows:
        if r["evidence_type"] == "text_snippet":
            L.append(f"- {r['row_id']} {r['metric']} comes from a press release found by text "
                     "pattern; it is unaudited and rounded. Confirm the snippet describes TOTAL "
                     f"company figures, not a segment: \"{r['snippet'][:160]}\"")

    comp = [r["row_id"] for r in rows if r["evidence_type"] == "computed"]
    if comp:
        L.append(f"- Computed by this tool, not reported by the company ({len(comp)} rows; formula "
                 f"in the CSV `formula` column, re-checked by check.py): {', '.join(comp)}.")
    L.append("- Risk-factor 'new / reworded / removed' labels come from a word-overlap "
             "heuristic (see risk_factor_changes.md); a reworded heading can appear as one "
             "new and one removed paragraph.")
    for d in man["documents"]:
        if d.get("reason"):
            L.append(f"- Document not found: {d['description']}: {d['reason']}.")
    L += ["- Only a short fixed list of standard XBRL tags is read. A company using different tags "
          "(e.g. other revenue tags) will show 'not found' even if the number exists.",
          "- Segment, product and geographic data is not extracted.",
          "- Business-summary and risk-factor text extraction depends on finding "
          "'Item 1' / 'Item 1A' headings in the HTML; unusual layouts can break it.", ""]

    # 3 -------------------------------------------------------------------
    L += ["## 3. Consistency checks run by this tool", ""]
    found_any = False
    compared = differ = 0
    for new_role, old_role in FIN_PAIRS:
        new_doc = docs.get(new_role, {})
        if new_doc.get("accession", NOT_FOUND) == NOT_FOUND:
            continue
        for r in rows:
            if r["source_role"] != old_role or r["evidence_type"] != "xbrl":
                continue
            tax, tag = r["xbrl_tag"].split(":")
            unit = r["units"]
            for f in cf["facts"].get(tax, {}).get(tag, {}).get("units", {}).get(unit, []):
                if f.get("accn") == new_doc["accession"] and f["end"] == r["period_end"] \
                        and f.get("start", "") == r["period_start"]:
                    found_any = True
                    compared += 1
                    if Decimal(str(f["val"])) != Decimal(str(r["value"])):
                        L.append(f"- POSSIBLE RESTATEMENT: {r['metric']} for {r['period_start'] or ''}"
                                 f"–{r['period_end']} was {r['value']} as originally filed ({r['row_id']}), "
                                 f"but the {new_role} filing reports {f['val']} as its comparative. "
                                 "The brief's change figures use the as-originally-filed value.")
                        differ += 1
                    break
    if found_any:
        L.append(f"- Restatement check: {compared} prior-year values were compared with the same "
                 f"values as reported in the latest filings' comparative columns; {differ} differ.")
    # period-length mismatch
    for new_role, old_role in FIN_PAIRS:
        for r in rows:
            if r["source_role"] == new_role and r["period_start"] and r["value"] != NOT_FOUND:
                o = next((x for x in rows if x["source_role"] == old_role and x["metric"] == r["metric"]
                          and x["period_type"] == r["period_type"] and x["period_start"]), None)
                if o:
                    a = (date.fromisoformat(r["period_end"]) - date.fromisoformat(r["period_start"])).days
                    b = (date.fromisoformat(o["period_end"]) - date.fromisoformat(o["period_start"])).days
                    if a != b:
                        L.append(f"- PERIOD LENGTH DIFFERS: {r['metric']} {r['period_type']} is {a} days "
                                 f"vs {b} days a year earlier ({r['row_id']} vs {o['row_id']}); "
                                 "growth rates are distorted (e.g. a 53-week year).")
                        break
    for r in rows:
        if r.get("cross_check", "").startswith("DOES NOT MATCH"):
            L.append(f"- RELEASE MISMATCH: {r['row_id']} {r['metric']} = {r['value']} {r['units']} "
                     f"{r['cross_check']}. Treat the release figure as unverified.")
        elif r.get("cross_check"):
            L.append(f"- {r['row_id']} {r['metric']}: {r['cross_check']}.")
    rel = next((r for r in rows if r["metric"] == "Revenue (release headline)"), None)
    imp = next((r for r in rows if r["metric"].startswith("Revenue, implied final quarter")), None)
    if rel and imp and rel["value"] != NOT_FOUND:
        L.append(f"- Release headline revenue ({rel['row_id']}: {rel['value']} {rel['units']}) vs implied "
                 f"final quarter from filings ({imp['row_id']}: {imp['value']} USD): "
                 + ("agree within the release's rounding." if rel["period_end"] == imp["period_end"] and
                    abs(float(rel["value"]) * (1e9 if rel["units"] == "USD billions" else 1e6)
                        - float(imp["value"])) <= (0.05e9 if rel["units"] == "USD billions" else 0.5e6)
                    else "DO NOT agree or cover different periods; investigate."))
    else:
        L.append("- Release-vs-filings revenue cross-check: not possible (missing value or periods differ).")
    L.append("")

    # 4 -------------------------------------------------------------------
    L += ["## 4. Counterarguments and alternative readings", "",
          "- A single-quarter year-on-year change can reflect product-launch timing, "
          "channel inventory or currency moves rather than a trend. Look at YTD and "
          "fiscal-year rows too.",
          "- All figures are GAAP as tagged in XBRL. Management may emphasise "
          "different (non-GAAP) measures in the release; those are not extracted.",
          "- Net income and EPS can move on one-off items (tax charges, legal "
          "settlements, investment gains). Read the income-tax and contingencies notes.",
          "- Diluted EPS growth can exceed net income growth because of share "
          "buybacks; that is not operating improvement.",
          "- Changed risk-factor wording is often legal or editorial. Equally, an "
          "unchanged risk factor does not mean the risk is unchanged.",
          "- Balance-sheet values are single-day snapshots and can be seasonal.", ""]

    # 5 -------------------------------------------------------------------
    L += ["## 5. Possibly stale assumptions", "",
          f"- Report generated {today.isoformat()}; filings fetched {man['fetched_utc']}."]
    for d in man["documents"]:
        if d.get("filing_date") and d["filing_date"] != NOT_FOUND:
            age = (today - date.fromisoformat(d["filing_date"])).days
            L.append(f"- {d['description']}: filed {d['filing_date']} ({age} days ago).")
    sh = max((r for r in rows if r["metric"].startswith("Shares outstanding")
              and r["value"] != NOT_FOUND), key=lambda r: r["period_end"], default=None)
    if sh:
        L.append(f"- Shares outstanding is as of {sh['period_end']} ({sh['row_id']}); it changes with buybacks.")
    L.append("- Risk factors are as of the latest 10-K filing date; events since then are not reflected.")
    k, q = docs.get("annual_latest", {}), docs.get("quarterly_latest", {})
    if k.get("report_date", NOT_FOUND) != NOT_FOUND and q.get("report_date", NOT_FOUND) != NOT_FOUND \
            and k["report_date"] > q["report_date"]:
        L.append(f"- The latest 10-Q (period ending {q['report_date']}) is OLDER than the latest 10-K "
                 f"(period ending {k['report_date']}). The 'latest quarter' comparison is therefore not "
                 "the most recent quarter; the most recent quarter appears only in the unaudited "
                 "earnings release and as an implied figure (fiscal year minus nine months).")
    L.append("- SEC fair-access: the tool cannot verify that SEC_CONTACT_EMAIL held a real, "
             "monitored contact address at fetch time. Confirm before presenting.")
    L.append("- The ticker-to-CIK mapping is the SEC's current list; tickers can be reassigned.")
    hs = man.get("edgar_history_start", "")
    if hs and hs != NOT_FOUND and (today - date.fromisoformat(hs)).days < 730:
        L.append(f"- WARNING: this registrant's EDGAR history (CIK {man['cik']}) starts on {hs}. "
                 "Earlier filings (older 10-Ks, prior-year 10-Qs) may be under a predecessor "
                 "registrant, e.g. after a reorganisation or re-domiciling. This tool does not "
                 "link registrants automatically; those items show 'not found'.")
    latest = max((d["filing_date"] for d in man["documents"]
                  if d.get("filing_date") and d["filing_date"] != NOT_FOUND), default="")
    r = sub["filings"]["recent"]
    later = sorted({(r["filingDate"][i], r["form"][i]) for i in range(len(r["form"]))
                    if r["filingDate"][i] > latest}, reverse=True)
    if later:
        L.append(f"- Filings made after {latest} that this tool did not read:")
        L += [f"  - {fd} {fm}" for fd, fm in later[:15]]
    else:
        L.append(f"- No filings after {latest} appear in the cached EDGAR history.")
    L.append("")

    # 6 -------------------------------------------------------------------
    L += ["## 6. What this tool is not allowed to do", "",
          "- Use any data source other than sec.gov (enforced in sec_client.py; "
          "tested in tests/test_canary.py).",
          "- Use any firm, client or personal data.",
          "- Give buy/sell/hold views, price targets, valuations or forecasts "
          "(check.py rejects such wording outside verbatim quotes).",
          "- Fill a gap with a guess or estimate: missing items say 'not found'.",
          "- Send data anywhere: the only network calls are GET requests to sec.gov.",
          "- Write the SEC contact email into code or output files (it is read "
          "from the SEC_CONTACT_EMAIL environment variable at run time).",
          "- Paraphrase or summarise filings with AI: the brief contains only "
          "verbatim quotes, CSV numbers and fixed template text.",
          "- Treat a catalyst score as a rating or prediction: it is a fixed-rule triage "
          "ordering, and the coverage playbook is template text, not derived from the filing.", ""]

    path = os.path.join(out_dir(ticker), "review.md")
    with open(path, "w") as f:
        f.write("\n".join(L) + "\n")
    print(f"wrote {os.path.relpath(path)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 review.py TICKER"))
