"""Step 2: extract key financials into output/<TICKER>/financials.csv.

Every row carries: value, units, period, form, accession, source URL, and
evidence, which is one of:
  xbrl          - value from SEC XBRL company facts (xbrl_tag says which
                  tag), plus, where found, the exact inline-XBRL element
                  from the filing document as `snippet`
  text_snippet  - value read from a sentence in the earnings release;
                  `snippet` is that exact sentence
  computed      - arithmetic on other rows; `formula` names them
  not_found     - nothing reliable was found; value is "not found"
"""
import csv
import json
import os
import re
import sys
from datetime import date, datetime
from decimal import Decimal

from common import (NOT_FOUND, html_to_flat_text, load_manifest, out_dir,
                    read_cached, read_cached_text)

# (metric label, taxonomy, candidate tags in priority order, unit, kind)
METRICS = [
    # RevenuesNetOfInterestExpense is the standard tag banks use for total
    # net revenue; the tag actually used is recorded in each row.
    ("Revenue", "us-gaap", ["RevenueFromContractWithCustomerExcludingAssessedTax",
                            "Revenues", "SalesRevenueNet", "RevenuesNetOfInterestExpense"],
     "USD", "duration"),
    ("Gross margin", "us-gaap", ["GrossProfit"], "USD", "duration"),
    ("Research and development expense", "us-gaap",
     ["ResearchAndDevelopmentExpense"], "USD", "duration"),
    ("Operating income", "us-gaap", ["OperatingIncomeLoss"], "USD", "duration"),
    ("Net income", "us-gaap", ["NetIncomeLoss"], "USD", "duration"),
    ("Diluted EPS", "us-gaap", ["EarningsPerShareDiluted"], "USD/shares", "duration"),
    ("Operating cash flow", "us-gaap",
     ["NetCashProvidedByUsedInOperatingActivities"], "USD", "duration"),
    ("Cash and cash equivalents", "us-gaap",
     ["CashAndCashEquivalentsAtCarryingValue"], "USD", "instant"),
    ("Total assets", "us-gaap", ["Assets"], "USD", "instant"),
    ("Total liabilities", "us-gaap", ["Liabilities"], "USD", "instant"),
    ("Shares outstanding (cover page)", "dei",
     ["EntityCommonStockSharesOutstanding"], "shares", "cover"),
]
FIN_ROLES = ["annual_latest", "annual_prior", "quarterly_latest", "quarterly_prior_year"]

FIELDS = ["row_id", "ticker", "metric", "value", "units", "period_type",
          "period_start", "period_end", "form", "accession", "filing_date",
          "source_role", "source_url", "evidence_type", "xbrl_tag",
          "xbrl_api_file", "snippet", "snippet_source_file", "snippet_match",
          "formula", "cross_check", "note"]


def days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def period_type(start, end):
    if not start:
        return "instant"
    n = days(start, end)
    # Ranges allow 52/53-week years and 12/16-week fiscal quarters (e.g. PepsiCo).
    if 80 <= n <= 115:
        return "quarter"
    if 160 <= n <= 200:
        return "six months YTD"
    if 245 <= n <= 290:
        return "nine months YTD"
    if 350 <= n <= 380:
        return "fiscal year"
    return "other duration"


# ------------------------------------------------------------ inline XBRL
def parse_ixbrl(html):
    """Return (contexts, elements) from an inline-XBRL filing document.

    contexts: id -> (start, end, has_dimensions)
    elements: list of dicts {name, context, value(Decimal), raw}
    """
    contexts = {}
    for cid, body in re.findall(
            r'<(?:\w+:)?context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</(?:\w+:)?context>',
            html, re.S):
        inst = re.search(r"<(?:\w+:)?instant>\s*([\d-]+)", body)
        st = re.search(r"<(?:\w+:)?startDate>\s*([\d-]+)", body)
        en = re.search(r"<(?:\w+:)?endDate>\s*([\d-]+)", body)
        dims = bool(re.search(r"<(?:\w+:)?(segment|scenario)\b", body))
        if inst:
            contexts[cid] = ("", inst.group(1), dims)
        elif st and en:
            contexts[cid] = (st.group(1), en.group(1), dims)
    elements = []
    for m in re.finditer(r"<ix:nonFraction\b([^>]*)>(.*?)</ix:nonFraction>", html, re.S):
        attrs = dict(re.findall(r'([\w:.-]+)="([^"]*)"', m.group(1)))
        shown = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        num = shown.replace(",", "").replace(" ", "")
        if num in ("", "-", "—", "–") or "fixed-zero" in attrs.get("format", ""):
            val = Decimal(0)
        else:
            try:
                val = Decimal(num)
            except Exception:
                continue
        val = val * (Decimal(10) ** int(attrs.get("scale", "0")))
        if attrs.get("sign") == "-":
            val = -val
        elements.append({"name": attrs.get("name", ""), "context": attrs.get("contextRef", ""),
                         "value": val, "raw": m.group(0)})
    return contexts, elements


def find_ix_snippet(ix, tag, start, end, value):
    """Exact inline-XBRL element in the filing that carries this fact."""
    contexts, elements = ix
    for el in elements:
        if el["name"] != tag:
            continue
        ctx = contexts.get(el["context"])
        if not ctx or ctx[2]:  # unknown context, or a segment/dimension breakdown
            continue
        if ctx[0] == (start or "") and ctx[1] == end and el["value"] == Decimal(str(value)):
            return el["raw"]
    return ""


# ------------------------------------------------------------ XBRL facts
def facts_for(cf, taxonomy, tag, unit, accn):
    try:
        return [f for f in cf["facts"][taxonomy][tag]["units"][unit] if f.get("accn") == accn]
    except KeyError:
        return []


def pick(facts, kind, report_date, form):
    """Facts for the filing's own period (not its comparative columns)."""
    out = {}
    for f in facts:
        start = f.get("start", "")
        if kind == "instant":
            if not start and f["end"] == report_date:
                out.setdefault("instant", f)
        elif kind == "cover":
            if not start:
                if "cover" not in out or f["end"] > out["cover"]["end"]:
                    out["cover"] = f
        else:
            if start and f["end"] == report_date:
                pt = period_type(start, f["end"])
                if form == "10-K" and pt != "fiscal year":
                    continue
                out.setdefault(pt, f)
    return out


def main(ticker):
    ticker = ticker.upper()
    man = load_manifest(ticker)
    docs = {d["role"]: d for d in man["documents"]}
    cf_doc = docs["xbrl_companyfacts"]
    cf = json.loads(read_cached(cf_doc["cache_file"]))
    rows = []

    def add(**kw):
        r = {k: "" for k in FIELDS}
        r.update(kw)
        r["ticker"] = ticker
        r["row_id"] = f"R{len(rows) + 1}"
        rows.append(r)
        return r

    # index for computed rows: (role, metric, period_type) -> row
    idx = {}

    for role in FIN_ROLES:
        d = docs.get(role)
        if not d or d["url"] == NOT_FOUND:
            for label, *_ in METRICS:
                add(metric=label, value=NOT_FOUND, source_role=role,
                    evidence_type="not_found", note=f"{role} filing not found")
            continue
        ix = parse_ixbrl(read_cached_text(d["cache_file"]))
        for label, tax, tags, unit, kind in METRICS:
            found = False
            for tag in tags:
                chosen = pick(facts_for(cf, tax, tag, unit, d["accession"]),
                              kind, d["report_date"], d["form"])
                if not chosen:
                    continue
                order = ["quarter", "six months YTD", "nine months YTD", "fiscal year",
                         "instant", "cover"]
                for pt in sorted(chosen, key=lambda p: order.index(p) if p in order else 99):
                    f = chosen[pt]
                    start = f.get("start", "")
                    full_tag = f"{tax}:{tag}"
                    snip = find_ix_snippet(ix, full_tag, start, f["end"], f["val"])
                    r = add(metric=label, value=f["val"], units=unit,
                            period_type="instant" if pt == "cover" else pt,
                            period_start=start, period_end=f["end"], form=d["form"],
                            accession=d["accession"], filing_date=f.get("filed", d["filing_date"]),
                            source_role=role, source_url=d["url"], evidence_type="xbrl",
                            xbrl_tag=full_tag, xbrl_api_file=cf_doc["cache_file"],
                            snippet=snip, snippet_source_file=d["cache_file"] if snip else "",
                            snippet_match="raw" if snip else "",
                            note="" if snip else "XBRL value not located as an inline "
                                                 "element in the filing document")
                    idx[(role, label, r["period_type"])] = r
                found = True
                break
            if not found:
                add(metric=label, value=NOT_FOUND, units=unit, form=d["form"],
                    accession=d["accession"], filing_date=d["filing_date"],
                    source_role=role, source_url=d["url"], evidence_type="not_found",
                    xbrl_tag=" | ".join(f"{tax}:{t}" for t in tags),
                    note="no fact for this filing's own period under these tags")

    # ---------------- earnings release (plain text, not XBRL)
    er = docs.get("earnings_release")
    release = {}
    if not er or er["url"] == NOT_FOUND:
        for label in ("Revenue (release headline)", "Diluted EPS (release headline)"):
            add(metric=label, value=NOT_FOUND, source_role="earnings_release",
                evidence_type="not_found", note="earnings release not found")
    else:
        text = html_to_flat_text(read_cached_text(er["cache_file"]))
        # The release's quarter-end: the latest "quarter ended <date>" /
        # "three months ended <date>" that falls 0-75 days before the 8-K was
        # filed. Earlier dates in a release are comparisons (prior quarter,
        # prior year), so they are ignored. None qualifying -> not found.
        qend = ""
        filed = date.fromisoformat(er["filing_date"])
        cands = []
        for m in re.finditer(r"(?:quarter|three months) ended ([A-Z][a-z]+\.? \d{1,2}, \d{4})", text):
            try:
                d = datetime.strptime(m.group(1).replace(".", ""), "%B %d, %Y").date()
            except ValueError:
                continue
            if 0 <= (filed - d).days <= 75:
                cands.append(d)
        if cands:
            qend = max(cands).isoformat()

        def sentence(pos):
            """Verbatim sentence or bullet around pos, at most ~400 characters."""
            a = max(text.rfind(". ", 0, pos) + 2, text.rfind("•", 0, pos) + 1,
                    text.rfind("·", 0, pos) + 1, pos - 200, 0)
            ends = [x for x in (text.find(". ", pos), text.find("•", pos), text.find("·", pos)) if x != -1]
            b = min(ends + [pos + 200, len(text)])
            if b < len(text) and text[b] == ".":
                b += 1
            return text[a:b].strip()

        patterns = [
            # Total revenue only: the word before "revenue" must be a bullet or
            # sentence start, or quarterly/total/net/record. This rejects
            # segment lines such as "Data Center revenue of ..." or
            # "Securities lending revenue of ...".
            ("Revenue (release headline)",
             r"(?:(?:^|[.•·]\s*)Revenues?|\b(?:[Qq]uarterly|[Tt]otal|[Nn]et|[Rr]ecord)\s+[Rr]evenues?)"
             r" (?:of|was|were) \$(\d[\d,]*(?:\.\d+)?) (billion|million)", None),
            ("Diluted EPS (release headline)",
             r"(?:(?:^|[.•·]\s*)Diluted|\b(?:[Qq]uarterly|GAAP)\s+[Dd]iluted) earnings per share "
             r"(?:\(EPS\) )?(?:of|was|were) \$(\d+\.\d+)", "USD/shares"),
        ]
        for label, pat, unit in patterns:
            m = re.search(pat, text)
            if not m:
                add(metric=label, value=NOT_FOUND, form="8-K EX-99.1",
                    accession=er["accession"], filing_date=er["filing_date"],
                    source_role="earnings_release", source_url=er["url"],
                    evidence_type="not_found", note=f"pattern not found: {pat}")
                continue
            u = unit or ("USD billions" if m.group(2) == "billion" else "USD millions")
            r = add(metric=label, value=m.group(1).replace(",", ""), units=u,
                    period_type="quarter" if qend else NOT_FOUND,
                    period_end=qend or NOT_FOUND, form="8-K EX-99.1",
                    accession=er["accession"], filing_date=er["filing_date"],
                    source_role="earnings_release", source_url=er["url"],
                    evidence_type="text_snippet", snippet=sentence(m.start(1)),
                    snippet_source_file=er["cache_file"], snippet_match="text",
                    note="unaudited press release figure, rounded by the company"
                         + ("" if qend else "; quarter-end date not found in release"))
            release[label] = r

    # ---------------- computed rows (formulas are re-checked by check.py)
    def pct(new, old, label, what):
        if not new or not old:
            return
        v = (Decimal(str(new["value"])) / Decimal(str(old["value"])) - 1) * 100
        r = add(metric=f"{label} change, {what}", value=f"{v:.4f}", units="percent",
                period_type=new["period_type"], period_start=new["period_start"],
                period_end=new["period_end"], source_role="computed",
                evidence_type="computed",
                formula=f"pct_change({new['row_id']},{old['row_id']})",
                note=f"({new['row_id']} / {old['row_id']} - 1) x 100")
        idx[("computed", label, what + new["period_type"])] = r

    for label, _, _, unit, kind in METRICS:
        if kind == "cover":
            continue
        for pt in ("quarter", "six months YTD", "nine months YTD", "instant"):
            pct(idx.get(("quarterly_latest", label, pt)),
                idx.get(("quarterly_prior_year", label, pt)), label, "vs prior year")
        for pt in ("fiscal year", "instant"):
            pct(idx.get(("annual_latest", label, pt)),
                idx.get(("annual_prior", label, pt)), label, "vs prior year")

    # Implied final quarter = fiscal year (10-K) minus nine-month YTD (10-Q),
    # only when both cover the same fiscal year. Used to cross-check the release.
    fy = idx.get(("annual_latest", "Revenue", "fiscal year"))
    ytd = idx.get(("quarterly_latest", "Revenue", "nine months YTD"))
    if fy and ytd and fy["period_start"] == ytd["period_start"] and fy["period_end"] > ytd["period_end"]:
        v = Decimal(str(fy["value"])) - Decimal(str(ytd["value"]))
        add(metric="Revenue, implied final quarter (fiscal year minus nine months)",
            value=str(v), units="USD", period_type="quarter",
            period_start=ytd["period_end"], period_end=fy["period_end"],
            source_role="computed", evidence_type="computed",
            formula=f"diff({fy['row_id']},{ytd['row_id']})",
            note=f"{fy['row_id']} - {ytd['row_id']}; period_start shown is the YTD end date")

    # ---------------- cross-check release headlines against filed XBRL figures.
    # A verbatim snippet proves where a number came from, not that it is the
    # company total for that quarter (it may be a segment, a full year, or a
    # non-GAAP/managed figure). Compare with a filed figure for the same
    # period-end where one exists: the latest 10-Q quarter, or the implied
    # final quarter (fiscal year minus nine months).
    implied = next((r for r in rows if r["metric"].startswith("Revenue, implied final quarter")), None)
    for label, metric in (("Revenue (release headline)", "Revenue"),
                          ("Diluted EPS (release headline)", "Diluted EPS")):
        r = release.get(label)
        if not r:
            continue
        if r["period_end"] in ("", NOT_FOUND):
            r["cross_check"] = "not checked: release period not found"
            continue
        cands = [x for x in rows if x["source_role"] == "quarterly_latest" and x["metric"] == metric
                 and x["period_type"] == "quarter" and x["period_end"] == r["period_end"]]
        if metric == "Revenue" and implied and implied["period_end"] == r["period_end"]:
            cands.append(implied)
        if not cands:
            r["cross_check"] = "no comparable filed figure for this period"
            continue
        c = cands[0]
        dec = len(r["value"].split(".")[1]) if "." in r["value"] else 0
        scale = {"USD billions": 1e9, "USD millions": 1e6}.get(r["units"], 1)
        tol = 0.5 * 10 ** -dec * scale + 1e-9
        same = abs(float(r["value"]) * scale - float(c["value"])) <= tol
        r["cross_check"] = (f"matches filed figure {c['row_id']} within rounding" if same else
                            f"DOES NOT MATCH filed figure {c['row_id']}: may be a segment, a different "
                            "period, or a non-GAAP/managed-basis figure")

    path = os.path.join(out_dir(ticker), "financials.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    n_nf = sum(r["evidence_type"] == "not_found" for r in rows)
    n_nosnip = sum(r["evidence_type"] == "xbrl" and not r["snippet"] for r in rows)
    print(f"wrote {os.path.relpath(path)}: {len(rows)} rows, {n_nf} not found, "
          f"{n_nosnip} XBRL rows without an inline snippet")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 extract.py TICKER"))
