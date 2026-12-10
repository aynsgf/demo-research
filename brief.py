"""Step 3: write output/<TICKER>/brief.md (and risk_factor_changes.md).

No AI writing and no paraphrasing: the brief contains only
  * verbatim quotes from cached filings (blockquote lines ending in [S#]),
  * numbers rendered from financials.csv (each line cites [R#] rows),
  * fixed template wording.
check.py verifies all of that.
"""
import csv
import json
import os
import re
import sys

from common import (NOT_FOUND, display_value, find_section, first_sentences,
                    html_to_lines, load_manifest, out_dir, read_cached_text,
                    word_count)

SOURCE_ORDER = ["annual_latest", "quarterly_latest", "quarterly_prior_year",
                "earnings_release", "annual_prior", "xbrl_companyfacts",
                "earnings_8k_index", "submissions", "ticker_map"]
SIM_SAME = 0.6  # Jaccard at/above this: same paragraph, reworded
CONTAIN = 0.9  # else containment at/above this: split/merged/shortened


def load_rows(ticker):
    with open(os.path.join(out_dir(ticker), "financials.csv")) as f:
        return list(csv.DictReader(f))


def source_ids(manifest):
    docs = {d["role"]: d for d in manifest["documents"]}
    ids, n = {}, 0
    for role in SOURCE_ORDER:
        if role in docs:
            n += 1
            ids[role] = (f"S{n}", docs[role])
    return ids


# ------------------------------------------------------------ risk factors
def risk_paragraphs(lines):
    sec = find_section(lines, r"^item\s*1a\b", r"^item\s*(1b|1c|2)\b")
    return [p for p in sec if word_count(p) >= 8 and "Form 10-K |" not in p]


def _words(p):
    return set(re.findall(r"[a-z0-9']+", p.lower()))


def overlap(a, b):
    """(Jaccard overlap, containment) of two word sets.

    Jaccard: share of all words used by both paragraphs.
    Containment: share of the shorter paragraph's words found in the longer
    one; high containment with low Jaccard means a paragraph was split,
    merged or shortened rather than rewritten.
    """
    if not a or not b:
        return 0.0, 0.0
    inter = len(a & b)
    return inter / len(a | b), inter / min(len(a), len(b))


def sentences(p):
    """Split on whitespace after . or ; so every piece is a verbatim substring."""
    return re.split(r"(?<=[.;])\s+(?=[A-Z\u201c\"(])", p)


def first_changed_sentence(p, other):
    """First sentence of p that does not appear in other (else p's first)."""
    others = set(sentences(other))
    for s in sentences(p):
        if s not in others and s[:1].isupper() and word_count(s) >= 6:
            return s
    return sentences(p)[0]


def diff_risks(new_pars, old_pars):
    old_w = [_words(p) for p in old_pars]
    new_w = [_words(p) for p in new_pars]
    out = {"new": [], "reworded": [], "restructured": [], "removed": [], "unchanged": 0}

    def best(w, pool):
        scored = [(overlap(w, x), i) for i, x in enumerate(pool)]
        j = max(scored, key=lambda t: t[0][0], default=((0, 0), -1))
        c = max((t[0][1] for t in scored), default=0)
        return j[0][0], j[1], c

    old_set, new_set = set(old_pars), set(new_pars)
    for p, w in zip(new_pars, new_w):
        if p in old_set:
            out["unchanged"] += 1
            continue
        jac, bi, cont = best(w, old_w)
        if jac >= SIM_SAME:
            out["reworded"].append((jac, p, old_pars[bi]))
        elif cont >= CONTAIN:
            out["restructured"].append((cont, p))
        else:
            out["new"].append((jac, p))
    for p, w in zip(old_pars, old_w):
        if p in new_set:
            continue
        jac, _, cont = best(w, new_w)
        if jac < SIM_SAME and cont < CONTAIN:
            out["removed"].append((jac, p))
    out["reworded"].sort(key=lambda x: x[0])  # most-changed first
    return out


def quote_line(text, sid):
    q, cut = first_sentences(text)
    return f"> {q}{' …' if cut else ''} [{sid}]"


# ------------------------------------------------------------ brief
def main(ticker):
    ticker = ticker.upper()
    man = load_manifest(ticker)
    rows = load_rows(ticker)
    S = source_ids(man)
    sid = lambda role: S[role][0] if role in S else "S?"
    doc = lambda role: S[role][1] if role in S else {"url": NOT_FOUND}
    have = lambda role: role in S and S[role][1]["url"] != NOT_FOUND

    def row(role, metric, ptype=None):
        for r in rows:
            if r["source_role"] == role and r["metric"] == metric and \
                    (ptype is None or r["period_type"] == ptype):
                return r
        return None

    def cell(r):
        if r is None:
            return f"{NOT_FOUND}"
        if r["value"] == NOT_FOUND:
            return f"{NOT_FOUND} [{r['row_id']}]"
        return f"{display_value(r['value'], r['units'])} [{r['row_id']}]"

    def period(r):
        if r is None or r["value"] == NOT_FOUND:
            return NOT_FOUND
        if r["period_start"]:
            return f"{r['period_type']}, {r['period_start']} to {r['period_end']}"
        return f"as of {r['period_end']}"

    L = []
    L.append(f"# Research brief: {man['company']} ({ticker})")
    L.append("")
    L.append("_Built only from public SEC EDGAR filings. Factual summary for review; "
             "it contains no investment view. Each factual line cites a row of "
             "financials.csv as [R#] or a source document as [S#] (see Sources). "
             "Lines starting with > are verbatim quotes. Read review.md before using this._")
    L.append("")

    # 1. Business summary --------------------------------------------------
    L.append("## Business summary")
    L.append("")
    biz = []
    if have("annual_latest"):
        lines = html_to_lines(read_cached_text(doc("annual_latest")["cache_file"]))
        sec = find_section(lines, r"^item\s*1\b(?!\s*[ab]\b)", r"^item\s*1a\b")
        biz = [p for p in sec if word_count(p) >= 15][:3]
    if biz:
        L.append(f"Opening paragraphs of Item 1 (Business) of the latest 10-K, quoted verbatim [{sid('annual_latest')}]:")
        L.append("")
        for p in biz:
            L.append(quote_line(p, sid("annual_latest")))
            L.append("")
    else:
        L.append(f"Business description: {NOT_FOUND} (Item 1 of the latest 10-K could not be located) [{sid('annual_latest')}]")
        L.append("")

    # 2. Key numbers -------------------------------------------------------
    L.append("## Key numbers")
    L.append("")
    for role, title in (("annual_latest", "Latest fiscal year (latest 10-K)"),
                        ("quarterly_latest", "Latest quarter (latest 10-Q)")):
        L.append(f"### {title} [{sid(role)}]")
        L.append("")
        L.append("| Metric | Period | Value |")
        L.append("|---|---|---|")
        for r in rows:
            if r["source_role"] == role:
                L.append(f"| {r['metric']} | {period(r)} | {cell(r)} |")
        L.append("")
    L.append(f"### Latest earnings release headline (8-K Ex. 99.1, unaudited) [{sid('earnings_release')}]")
    L.append("")
    L.append("| Metric | Period | Value | Cross-check against filings |")
    L.append("|---|---|---|---|")
    for r in rows:
        if r["source_role"] == "earnings_release":
            p = f"quarter ended {r['period_end']}" if r["period_end"] not in ("", NOT_FOUND) else NOT_FOUND
            cc = r.get("cross_check", "")
            cc = re.sub(r"\b(R\d+)\b", r"[\1]", cc) if cc else ("not applicable" if r["value"] == NOT_FOUND else "")
            L.append(f"| {r['metric']} | {p} | {cell(r)} | {cc} |")
    L.append("")

    # 3. What changed ------------------------------------------------------
    L.append("## What changed")
    L.append("")
    comp = {r["formula"]: r for r in rows if r["evidence_type"] == "computed"}

    def change_table(new_role, old_role, title):
        L.append(f"### {title} [{sid(new_role)}] [{sid(old_role)}]")
        L.append("")
        L.append("| Metric | Latest period | Latest | Prior year | Change |")
        L.append("|---|---|---|---|---|")
        n = 0
        for r in rows:
            if r["source_role"] != new_role or r["value"] == NOT_FOUND or r["metric"].startswith("Shares"):
                continue
            old = row(old_role, r["metric"], r["period_type"])
            ch = comp.get(f"pct_change({r['row_id']},{old['row_id']})") if old else None
            L.append(f"| {r['metric']} | {period(r)} | {cell(r)} | {cell(old)} | {cell(ch)} |")
            n += 1
        if not n:
            L.append(f"| {NOT_FOUND} [{sid(new_role)}] | | | | |")
        L.append("")

    change_table("quarterly_latest", "quarterly_prior_year",
                 "Latest 10-Q vs the same period one year earlier (prior-year values as originally filed)")
    change_table("annual_latest", "annual_prior", "Latest fiscal year vs prior fiscal year")

    rel_rev = row("earnings_release", "Revenue (release headline)")
    implied = next((r for r in rows if r["metric"].startswith("Revenue, implied final quarter")), None)
    L.append(f"### Earnings release vs filings [{sid('earnings_release')}] [{sid('annual_latest')}] [{sid('quarterly_latest')}]")
    L.append("")
    if rel_rev and rel_rev["value"] != NOT_FOUND and implied and rel_rev["period_end"] == implied["period_end"]:
        a = float(rel_rev["value"]) * (1e9 if rel_rev["units"] == "USD billions" else 1e6)
        dec = len(rel_rev["value"].split(".")[1]) if "." in rel_rev["value"] else 0
        tol = 0.5 * 10 ** -dec * (1e9 if rel_rev["units"] == "USD billions" else 1e6)
        verdict = ("These agree within the release's rounding."
                   if abs(a - float(implied["value"])) <= tol else
                   "These do NOT agree within the release's rounding; see review.md.")
        L.append(f"- Release headline revenue for the quarter ended {rel_rev['period_end']}: "
                 f"{cell(rel_rev)}. Implied from filings (fiscal year minus nine-month YTD): "
                 f"{cell(implied)}. {verdict}")
    else:
        L.append(f"- Cross-check of release revenue against filings: {NOT_FOUND} "
                 f"(periods do not line up or a value is missing) [{sid('earnings_release')}]")
    L.append("")

    # Risk factors ---------------------------------------------------------
    L.append("## Risk factors: new or reworded (Item 1A, latest 10-K vs prior 10-K)")
    L.append("")
    if have("annual_latest") and have("annual_prior"):
        new_p = risk_paragraphs(html_to_lines(read_cached_text(doc("annual_latest")["cache_file"])))
        old_p = risk_paragraphs(html_to_lines(read_cached_text(doc("annual_prior")["cache_file"])))
    else:
        new_p = old_p = []
    if not new_p or not old_p:
        L.append(f"- Risk-factor comparison: {NOT_FOUND} (Item 1A could not be located in both the latest and prior 10-K) "
                 f"[{sid('annual_latest')}] [{sid('annual_prior')}]")
        L.append("")
        diff = None
    else:
        diff = diff_risks(new_p, old_p)
        L.append(f"Method: paragraphs of Item 1A compared by word overlap. Split, merged or shortened "
                 f"paragraphs are not shown here. Full list with scores in risk_factor_changes.md "
                 f"[{sid('annual_latest')}] [{sid('annual_prior')}]")
        L.append("")
        L.append(f"**New paragraphs** (no close match in the prior 10-K; first sentence shown) [{sid('annual_latest')}]:")
        L.append("")
        if not diff["new"]:
            L.append(f"- None detected [{sid('annual_latest')}]")
        for _, p in diff["new"][:8]:
            L.append(quote_line(p, sid("annual_latest")))
            L.append("")
        if len(diff["new"]) > 8:
            L.append(f"- More new paragraphs are listed in risk_factor_changes.md [{sid('annual_latest')}]")
            L.append("")
        L.append(f"**Most-reworded paragraphs** (latest wording, then prior wording) "
                 f"[{sid('annual_latest')}] [{sid('annual_prior')}]:")
        L.append("")
        if not diff["reworded"]:
            L.append(f"- None detected [{sid('annual_latest')}]")
        for _, p, o in diff["reworded"][:5]:
            L.append(f"Latest wording (first changed sentence) [{sid('annual_latest')}]:")
            L.append("")
            L.append(quote_line(first_changed_sentence(p, o), sid("annual_latest")))
            L.append("")
            L.append(f"Prior wording (first changed sentence) [{sid('annual_prior')}]:")
            L.append("")
            L.append(quote_line(first_changed_sentence(o, p), sid("annual_prior")))
            L.append("")
        L.append(f"**Paragraphs in the prior 10-K with no close match in the latest** [{sid('annual_prior')}]:")
        L.append("")
        if not diff["removed"]:
            L.append(f"- None detected [{sid('annual_prior')}]")
        for _, p in diff["removed"][:5]:
            L.append(quote_line(p, sid("annual_prior")))
            L.append("")

    # Open questions -------------------------------------------------------
    L.append("## Open questions")
    L.append("")
    q = []
    nf = [r for r in rows if r["value"] == NOT_FOUND]
    if nf:
        q.append("Where are the values marked not found reported, if at all? "
                 + " ".join(f"[{r['row_id']}]" for r in nf))
    rq = row("quarterly_latest", "Revenue", "quarter")
    if rq:
        q.append(f"Which products, services or regions drove the quarterly revenue change? "
                 f"Segment data is not extracted by this tool [{rq['row_id']}]")
    ni, eps = row("quarterly_latest", "Net income", "quarter"), row("quarterly_latest", "Diluted EPS", "quarter")
    if ni and eps:
        q.append(f"How much of the diluted EPS change reflects a lower share count rather than "
                 f"net income growth? [{ni['row_id']}] [{eps['row_id']}]")
    if diff and (diff["new"] or diff["reworded"]):
        q.append(f"What prompted the new and reworded risk-factor paragraphs, and are any "
                 f"tied to a specific event? [{sid('annual_latest')}] [{sid('annual_prior')}]")
    q.append(f"Has anything material been filed after the documents used here? "
             f"Check the EDGAR filing history [{sid('submissions')}]")
    for x in q:
        L.append(f"- {x}")
    L.append("")

    # Sources --------------------------------------------------------------
    L.append("## Sources")
    L.append("")
    for role, (s, d) in S.items():
        extra = (f", filed {d['filing_date']}, period {d['report_date']}, accession {d['accession']}"
                 if d.get("accession") and d["accession"] != NOT_FOUND else "")
        cache = f" (cached: {d['cache_file']})" if d.get("cache_file") else ""
        reason = f" ({d['reason']})" if d.get("reason") else ""
        L.append(f"- [{s}] {d['description']}{extra}: {d['url']}{cache}{reason}")
    L.append("")
    L.append(f"Retrieval log with timestamps: logs/retrieval_log.csv. Filings fetched {man['fetched_utc']}.")

    path = os.path.join(out_dir(ticker), "brief.md")
    with open(path, "w") as f:
        f.write("\n".join(L) + "\n")
    print(f"wrote {os.path.relpath(path)}")

    if diff:
        R = [f"# Risk-factor paragraph comparison: {ticker}", "",
             f"Latest 10-K [{sid('annual_latest')}] {doc('annual_latest')['url']}",
             f"Prior 10-K [{sid('annual_prior')}] {doc('annual_prior')['url']}", "",
             f"Paragraphs (8+ words) in Item 1A: latest {len(new_p)}, prior {len(old_p)}; "
             f"unchanged word-for-word: {diff['unchanged']}.",
             f"'Reworded' = Jaccard word overlap >= {SIM_SAME} with a prior paragraph; 'restructured' = "
             f"otherwise >= {CONTAIN} of its words contained in a prior paragraph (split/merged/shortened). This is a "
             "heuristic: formatting or paragraph-split changes can look like rewording.", "",
             f"## New ({len(diff['new'])})", ""]
        R += [f"- (best overlap {s:.2f}) {p}" for s, p in diff["new"]]
        R += ["", f"## Reworded ({len(diff['reworded'])}), most-changed first", ""]
        for s, p, o in diff["reworded"]:
            R += [f"- (overlap {s:.2f})", f"  - LATEST: {p}", f"  - PRIOR:  {o}"]
        R += ["", f"## Restructured: split, merged or shortened ({len(diff['restructured'])})", ""]
        R += [f"- (containment {s:.2f}) {p}" for s, p in diff["restructured"]]
        R += ["", f"## Removed / no close match ({len(diff['removed'])})", ""]
        R += [f"- (best overlap {s:.2f}) {p}" for s, p in diff["removed"]]
        with open(os.path.join(out_dir(ticker), "risk_factor_changes.md"), "w") as f:
            f.write("\n".join(R) + "\n")
        # Same data, structured, for the dashboard's filterable view.
        items = ([{"change": "new", "score": round(sc, 3), "latest": p, "prior": "",
                   "latest_source": sid("annual_latest"), "prior_source": ""} for sc, p in diff["new"]]
                 + [{"change": "reworded", "score": round(sc, 3), "latest": p, "prior": o,
                     "latest_source": sid("annual_latest"), "prior_source": sid("annual_prior")}
                    for sc, p, o in diff["reworded"]]
                 + [{"change": "restructured", "score": round(sc, 3), "latest": p, "prior": "",
                     "latest_source": sid("annual_latest"), "prior_source": ""}
                    for sc, p in diff["restructured"]]
                 + [{"change": "removed", "score": round(sc, 3), "latest": "", "prior": p,
                     "latest_source": "", "prior_source": sid("annual_prior")} for sc, p in diff["removed"]])
        with open(os.path.join(out_dir(ticker), "risk_factor_changes.json"), "w") as f:
            json.dump({"ticker": ticker, "latest_10k": doc("annual_latest")["url"],
                       "prior_10k": doc("annual_prior")["url"], "unchanged": diff["unchanged"],
                       "items": items}, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 brief.py TICKER"))
