"""Step 6: build the static one-page site from what is already in output/.

Usage:  python3 build_site.py              write docs/index.html
        python3 build_site.py --check      exit 1 if docs/index.html is stale

Reads only files this repository already wrote (output/<TICKER>/*.json,
financials.csv, check_report.md, brief.md) plus tickers.txt, and fills the
placeholder in site/template.html with that snapshot. It makes no network
request of its own, and it never reads the contact email.

Nothing is computed here that the pipeline did not already write: every value
on the page comes from a row of financials.csv, a signal in catalysts.json or
a count in risk_factor_changes.json, and keeps the row id (R#, C#) that
check.py verified. Where a company has no value, "not found" is carried
through rather than replaced with a number.
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "output")
TEMPLATE = os.path.join(ROOT, "site", "template.html")
# docs/ is the folder GitHub Pages can serve from, if that is ever switched on
# in the repository settings. Nothing here publishes the page by itself.
TARGET = os.path.join(ROOT, "docs", "index.html")
PLACEHOLDER = "__LUMEN_DATA__"
NOT_FOUND = "not found"

# How many of each are carried onto the page. The rest stay in output/.
MAX_SIGNALS = 6
MAX_SCANNED_8KS = 5
MAX_RISK_EXCERPTS = 3
QUOTE_CHARS = 460
RISK_CHARS = 440

QUARTER_METRICS = ["Revenue", "Operating income", "Net income", "Diluted EPS"]
ANNUAL_METRICS = ["Revenue", "Operating income", "Net income", "Diluted EPS",
                  "Operating cash flow", "Cash and cash equivalents",
                  "Total assets", "Total liabilities"]
# New risk paragraphs first, then restructured, reworded and dropped.
CHANGE_ORDER = {"new": 0, "restructured": 1, "reworded": 2, "removed": 3}


def read_tickers():
    """tickers.txt, in file order: [(ticker, sector), ...]."""
    out = []
    with open(os.path.join(ROOT, "tickers.txt"), encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split(",")]
            out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out


def read_json(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def number(value):
    """A CSV value as a float, or None when the pipeline wrote "not found"."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def trim(text, limit):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "\u2026"


def metric_pair(rows, new_role, old_role, metric, period_type=None):
    """One metric with its prior-period value and the pct_change row id."""
    def find(role):
        for r in rows:
            if (r["source_role"] == role and r["metric"] == metric
                    and (period_type is None or r["period_type"] == period_type)):
                return r
        return None

    new, old = find(new_role), find(old_role)
    if not new:
        return None
    change = None
    if old:
        formula = "pct_change(%s,%s)" % (new["row_id"], old["row_id"])
        change = next((r for r in rows if r["formula"] == formula), None)
    return {
        "m": metric,
        "v": number(new["value"]),
        "u": new["units"],
        "p": number(old["value"]) if old else None,
        "y": round(number(change["value"]), 1) if change else None,
        "id": new["row_id"],
        "cid": change["row_id"] if change else None,
        "e": new["period_end"],
        "f": new["form"],
        "url": new["source_url"],
    }


def risk_section(company_dir):
    """Item 1A diff counts, or the reason the comparison could not be made."""
    risk = read_json(os.path.join(company_dir, "risk_factor_changes.json"))
    if risk is None:
        why = ""
        brief = os.path.join(company_dir, "brief.md")
        if os.path.exists(brief):
            with open(brief, encoding="utf-8") as fh:
                for line in fh:
                    if "Risk-factor comparison" in line:
                        why = trim(re.sub(r"\[S\d+\]", "", line.lstrip("- ")), 220)
                        break
        return {"miss": why or ("Risk-factor comparison: %s (Item 1A could not be "
                                "located in both 10-Ks)" % NOT_FOUND)}
    items = sorted(risk.get("items") or [],
                   key=lambda i: (CHANGE_ORDER.get(i.get("change"), 9), i.get("score") or 0))
    return {
        "n": sum(1 for i in items if i.get("change") == "new"),
        "c": sum(1 for i in items if i.get("change") in ("reworded", "restructured")),
        "r": sum(1 for i in items if i.get("change") == "removed"),
        "u": risk.get("unchanged", 0),
        "lu": risk.get("latest_10k", ""),
        "pu": risk.get("prior_10k", ""),
        "top": [{"c": i.get("change", ""), "s": i.get("score"),
                 "t": trim(i.get("latest") or i.get("prior") or "", RISK_CHARS)}
                for i in items[:MAX_RISK_EXCERPTS]],
    }


def check_result(company_dir):
    """The headline line of check_report.md: (result, failures, warnings)."""
    path = os.path.join(company_dir, "check_report.md")
    if not os.path.exists(path):
        return "?", 0, 0
    with open(path, encoding="utf-8") as fh:
        found = re.search(r"Result:\s*(\w+)\s*\((\d+) failures?, (\d+) warnings?", fh.read())
    return (found.group(1), int(found.group(2)), int(found.group(3))) if found else ("?", 0, 0)


def company_payload(ticker, sector):
    """Everything the page shows for one company, or None if it has no output."""
    company_dir = os.path.join(OUT_DIR, ticker)
    manifest = read_json(os.path.join(company_dir, "manifest.json"))
    financials = os.path.join(company_dir, "financials.csv")
    if not manifest or not os.path.exists(financials):
        return None
    with open(financials, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    quarter = [m for m in (metric_pair(rows, "quarterly_latest", "quarterly_prior_year", name, "quarter")
                           for name in QUARTER_METRICS) if m]
    annual = [m for m in (metric_pair(rows, "annual_latest", "annual_prior", name)
                          for name in ANNUAL_METRICS) if m]
    quarter_end = next((m["e"] for m in quarter if m["v"] is not None), "")
    annual_row = next((r for r in rows if r["source_role"] == "annual_latest"), None)

    catalysts = read_json(os.path.join(company_dir, "catalysts.json")) or {}
    signals = [{
        "id": s.get("id", ""), "e": s.get("event_type", ""), "it": s.get("item", ""),
        "d": s.get("filing_date", ""), "sc": s.get("score", 0), "fm": s.get("form", ""),
        "q": trim(s.get("snippet", ""), QUOTE_CHARS), "u": s.get("url", ""),
        "g": (s.get("playbook") or {}).get("group", ""),
        "a": ((s.get("playbook") or {}).get("actions") or [])[:3],
        "loc": s.get("snippet_location", ""),
    } for s in (catalysts.get("signals") or [])[:MAX_SIGNALS]]

    result, failures, warnings = check_result(company_dir)
    documents = {d["role"]: d for d in manifest.get("documents", [])}
    return {
        "t": ticker, "n": manifest.get("company", ticker), "cik": manifest.get("cik", ""),
        "s": sector, "chk": result, "fail": failures, "warn": warnings, "nrows": len(rows),
        "k10": documents.get("annual_latest", {}).get("filing_date", ""),
        "k10u": documents.get("annual_latest", {}).get("url", ""),
        "q10": documents.get("quarterly_latest", {}).get("filing_date", ""),
        "q10u": documents.get("quarterly_latest", {}).get("url", ""),
        "rel": documents.get("earnings_release", {}).get("filing_date", ""),
        "fy": (annual_row or {}).get("period_end", ""),
        "qe": quarter_end, "kpi": quarter, "ann": annual,
        "cs": catalysts.get("composite_score", 0),
        "cn": catalysts.get("eightk_signal_count", 0),
        "sig": signals, "note": trim(catalysts.get("risk_surge_note", ""), 220),
        "scan": [{"d": k.get("filing_date", ""), "i": k.get("items", ""),
                  "u": k.get("url", ""), "f": k.get("form", "")}
                 for k in (catalysts.get("scanned_8ks") or [])[:MAX_SCANNED_8KS]],
        "rk": risk_section(company_dir),
        "fetched": (manifest.get("fetched_utc") or "")[:10],
    }


def build_payload():
    companies = [c for c in (company_payload(t, s) for t, s in read_tickers()) if c]
    companies.sort(key=lambda c: c["t"])
    return {
        "generated": max((c["fetched"] for c in companies), default=""),
        "n": len(companies),
        "pass": sum(1 for c in companies if c["chk"] == "PASS"),
        "rows": sum(c["nrows"] for c in companies),
        "sigs": sum(len(c["sig"]) for c in companies),
        "companies": companies,
    }


def render(payload):
    """The template with the snapshot embedded, ready to write."""
    with open(TEMPLATE, encoding="utf-8") as fh:
        template = fh.read()
    if template.count(PLACEHOLDER) != 1:
        raise SystemExit("site/template.html must contain %s exactly once" % PLACEHOLDER)
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    # "<" would end the <script> element early; U+2028/9 break JSON.parse.
    data = data.replace("<", "\\u003c").replace("\u2028", " ").replace("\u2029", " ")
    return template.replace(PLACEHOLDER, data)


def main(argv):
    payload = build_payload()
    if not payload["companies"]:
        raise SystemExit("no company output found in %s - run run_all.py first" % OUT_DIR)
    page = render(payload)

    if "--check" in argv:
        current = open(TARGET, encoding="utf-8").read() if os.path.exists(TARGET) else ""
        if current == page:
            print("docs/index.html is up to date (%d companies)" % payload["n"])
            return 0
        print("docs/index.html is stale - run: python3 build_site.py")
        return 1

    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("docs/index.html: %d companies, %d traced figures, %d catalyst signals, "
          "%d/%d pass, snapshot of %s (%.0f KB)"
          % (payload["n"], payload["rows"], payload["sigs"], payload["pass"],
             payload["n"], payload["generated"] or NOT_FOUND, len(page.encode()) / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
