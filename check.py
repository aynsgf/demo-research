"""Step 5: traceability checks. Exits with status 1 if anything fails.

  1. CSV rows: every XBRL value exists in the cached SEC XBRL file; every
     snippet is found verbatim in its cached source file and carries the
     row's value; every computed row recomputes; every source URL is in
     the manifest.
  2. Brief: every number outside quotes/Sources matches a CSV row cited on
     the same line; every date matches a cited row or source; every quote
     (> line) is verbatim in its cited source; every [R#]/[S#] resolves;
     every factual line carries a citation; no investment-view wording.
  3. Retrieval log: every downloaded source is logged and its cache file exists.
  4. If SEC_CONTACT_EMAIL is set: the email appears in no file in the repo.

Deliberately does not import brief.py or extract.py, and does not use their
number formatting, so it checks their output independently.
"""
import csv
import json
import os
import re
import sys
from decimal import Decimal

from common import NOT_FOUND, ROOT, html_to_flat_text, normalize_ws, out_dir, read_cached, read_cached_text

UNIT_SCALE = {"USD": 1, "USD millions": 1e6, "USD billions": 1e9,
              "USD/shares": 1, "shares": 1, "percent": 1}
CLAIM_SECTIONS = ("business summary", "key numbers", "what changed", "risk factors")
LABELS = re.compile(r"\b(?:10-K|10-Q|8-K|Ex\. 99\.1|EX-99\.1|Item 1A|Item 1B|Item 1|Item 2\.02)\b")
BANNED = re.compile(r"\b(buy|sell|selling|hold rating|price target|target price|undervalued|"
                    r"overvalued|outperform|underperform|recommend\w*|upside|downside|"
                    r"fair value estimate)\b", re.I)
NUM = re.compile(r"(?<![\w.])([+\-−]?)(\$?)(\d[\d,]*(?:\.\d+)?)(%?)(\s+(?:million|billion))?")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

failures, warnings = [], []


def fail(section, msg):
    failures.append(f"[{section}] {msg}")


def flat(rel, cache={}):
    if rel not in cache:
        cache[rel] = html_to_flat_text(read_cached_text(rel))
    return cache[rel]


def raw(rel, cache={}):
    if rel not in cache:
        cache[rel] = read_cached_text(rel)
    return cache[rel]


def ix_value(snippet):
    """Independently parse an <ix:nonFraction> element: (name, Decimal value)."""
    m = re.match(r"<ix:nonFraction\b([^>]*)>(.*)</ix:nonFraction>$", snippet, re.S)
    if not m:
        return None, None
    attrs = dict(re.findall(r'([\w:.-]+)="([^"]*)"', m.group(1)))
    shown = re.sub(r"<[^>]+>", "", m.group(2)).strip().replace(",", "")
    try:
        v = Decimal(0) if shown in ("", "-", "—", "–") else Decimal(shown)
    except Exception:
        return attrs.get("name"), None
    v *= Decimal(10) ** int(attrs.get("scale", "0"))
    return attrs.get("name"), (-v if attrs.get("sign") == "-" else v)


# --------------------------------------------------------------------- CSV
def check_csv(ticker, man, rows):
    docs = {d["role"]: d for d in man["documents"]}
    urls = {d["url"] for d in man["documents"]}
    cf = json.loads(read_cached(docs["xbrl_companyfacts"]["cache_file"]))
    by_id = {r["row_id"]: r for r in rows}
    for r in rows:
        rid, ev = r["row_id"], r["evidence_type"]
        if r["value"] == NOT_FOUND:
            if ev != "not_found":
                fail("csv", f"{rid}: value 'not found' but evidence_type={ev}")
            continue
        if ev == "not_found":
            fail("csv", f"{rid}: evidence_type not_found but has a value")
            continue
        if not r["units"] or not r["period_end"]:
            fail("csv", f"{rid}: missing units or period")
        if ev in ("xbrl", "text_snippet") and r["source_url"] not in urls:
            fail("csv", f"{rid}: source_url not in manifest")
        if ev == "xbrl":
            tax, tag = r["xbrl_tag"].split(":")
            facts = cf["facts"].get(tax, {}).get(tag, {}).get("units", {}).get(r["units"], [])
            ok = any(f.get("accn") == r["accession"] and f["end"] == r["period_end"]
                     and f.get("start", "") == r["period_start"]
                     and Decimal(str(f["val"])) == Decimal(r["value"]) for f in facts)
            if not ok:
                fail("csv", f"{rid}: {r['xbrl_tag']}={r['value']} not found in cached XBRL facts "
                            f"for accession {r['accession']}")
            if r["snippet"]:
                if r["snippet"] not in raw(r["snippet_source_file"]):
                    fail("csv", f"{rid}: inline-XBRL snippet not found in {r['snippet_source_file']}")
                name, v = ix_value(r["snippet"])
                if name != r["xbrl_tag"] or v != Decimal(r["value"]):
                    fail("csv", f"{rid}: snippet says {name}={v}, row says {r['xbrl_tag']}={r['value']}")
            else:
                warnings.append(f"{rid}: XBRL row has no inline snippet (tag-only evidence)")
        elif ev == "text_snippet":
            if not r["snippet"]:
                fail("csv", f"{rid}: text_snippet row has an empty snippet")
            elif normalize_ws(r["snippet"]) not in flat(r["snippet_source_file"]):
                fail("csv", f"{rid}: snippet not found verbatim in {r['snippet_source_file']}")
            else:
                nums = {m.group(3).replace(",", "") for m in NUM.finditer(r["snippet"])}
                if r["value"] not in nums:
                    fail("csv", f"{rid}: value {r['value']} does not appear in its snippet")
        elif ev == "computed":
            m = re.fullmatch(r"(pct_change|diff)\((R\d+),(R\d+)\)", r["formula"])
            if not m or m.group(2) not in by_id or m.group(3) not in by_id:
                fail("csv", f"{rid}: bad formula {r['formula']!r}")
                continue
            a, b = Decimal(by_id[m.group(2)]["value"]), Decimal(by_id[m.group(3)]["value"])
            want = (a / b - 1) * 100 if m.group(1) == "pct_change" else a - b
            if abs(want - Decimal(r["value"])) > Decimal("0.0001"):
                fail("csv", f"{rid}: formula gives {want}, row says {r['value']}")
        else:
            fail("csv", f"{rid}: unknown evidence_type {ev!r}")


# ------------------------------------------------------------------- brief
def check_brief(ticker, man, rows):
    text = open(os.path.join(out_dir(ticker), "brief.md")).read().splitlines()
    by_id = {r["row_id"]: r for r in rows}
    by_url = {d["url"]: d for d in man["documents"]}
    sources = {}
    in_sources = False
    for line in text:
        if line.startswith("## "):
            in_sources = line.strip().lower() == "## sources"
        elif in_sources:
            m = re.match(r"- \[(S\d+)\] .*?: (not found|https://\S+)", line)
            if m:
                d = by_url.get(m.group(2))
                if d is None and m.group(2) != NOT_FOUND:
                    fail("brief", f"Sources: {m.group(1)} URL not in manifest: {m.group(2)}")
                else:
                    sources[m.group(1)] = d or {}
                    if d and d.get("filing_date") and d["filing_date"] not in ("", NOT_FOUND) \
                            and f"filed {d['filing_date']}" not in line:
                        fail("brief", f"Sources: {m.group(1)} filing date does not match manifest")

    section = ""
    for i, line in enumerate(text, 1):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        if section == "sources":
            continue
        r_ids = re.findall(r"\[(R\d+)\]", line)
        s_ids = re.findall(r"\[(S\d+)\]", line)
        for x in r_ids:
            if x not in by_id:
                fail("brief", f"line {i}: cites {x}, which is not in the CSV")
        for x in s_ids:
            if x not in sources:
                fail("brief", f"line {i}: cites {x}, which is not in Sources")
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("|---") or stripped == ">":
            continue

        # quotes: must be verbatim in the cited source
        if stripped.startswith("> "):
            m = re.match(r"> (.*?)( …)? \[(S\d+)\]$", stripped)
            if not m:
                fail("brief", f"line {i}: quote without a single trailing [S#] citation")
                continue
            d = sources.get(m.group(3))
            if not d or not d.get("cache_file"):
                fail("brief", f"line {i}: quote cites a source with no cached file")
            elif normalize_ws(m.group(1)) not in flat(d["cache_file"]):
                fail("brief", f"line {i}: quote not found verbatim in {m.group(3)}")
            continue

        # citation required on factual lines
        is_header = i < len(text) and text[i].strip().startswith("|---")
        if any(section.startswith(s) for s in CLAIM_SECTIONS) and not is_header \
                and not (r_ids or s_ids):
            fail("brief", f"line {i}: factual line has no citation: {stripped[:80]}")

        if BANNED.search(line):
            fail("brief", f"line {i}: investment-view wording: {BANNED.search(line).group(0)!r}")

        cited = [by_id[x] for x in r_ids if x in by_id]
        allowed_dates = {r[k] for r in cited for k in ("period_start", "period_end", "filing_date")}
        for x in s_ids:
            d = sources.get(x) or {}
            allowed_dates |= {d.get("filing_date"), d.get("report_date")}
        body = re.sub(r"\[[RS]\d+\]", " ", line)
        for dt in DATE.findall(body):
            if dt not in allowed_dates:
                fail("brief", f"line {i}: date {dt} does not match any cited row or source")
        body = LABELS.sub(" ", DATE.sub(" ", body))
        for m in NUM.finditer(body):
            sign, dollar, num, pct, word = m.groups()
            tok = float(num.replace(",", "")) * (-1 if sign in "-−" and sign else 1)
            dec = len(num.split(".")[1]) if "." in num else 0
            scale = {"million": 1e6, "billion": 1e9}.get((word or "").strip(), 1)
            tol = 0.5 * 10 ** -dec * scale + 1e-9
            ok = False
            for r in cited:
                if r["value"] in ("", NOT_FOUND):
                    continue
                if bool(pct) != (r["units"] == "percent"):
                    continue
                if bool(dollar) != r["units"].startswith("USD"):
                    continue
                if abs(tok * scale - float(r["value"]) * UNIT_SCALE.get(r["units"], 1)) <= tol:
                    ok = True
                    break
            if not ok:
                fail("brief", f"line {i}: number {m.group(0).strip()!r} does not match any CSV row cited on this line")


# --------------------------------------------------------------------- log
def check_log(man):
    log_path = os.path.join(ROOT, "logs", "retrieval_log.csv")
    if not os.path.exists(log_path):
        fail("log", "logs/retrieval_log.csv missing")
        return
    with open(log_path) as f:
        logged = {r["url"] for r in csv.DictReader(f)}
    for d in man["documents"]:
        if d["url"] == NOT_FOUND:
            continue
        if d["url"] not in logged:
            fail("log", f"{d['role']}: URL not in retrieval log")
        if not d.get("cache_file") or not os.path.exists(os.path.join(ROOT, d["cache_file"])):
            fail("log", f"{d['role']}: cached file missing")


def check_no_email():
    email = os.environ.get("SEC_CONTACT_EMAIL", "").strip().lower()
    if not email:
        warnings.append("SEC_CONTACT_EMAIL not set in this shell, so the email-leak scan was skipped")
        return
    needle = email.encode()
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [x for x in dn if x not in (".git", "cache") and not x.startswith(".venv")]
        for name in fn:
            p = os.path.join(dp, name)
            with open(p, "rb") as f:
                if needle in f.read().lower():
                    fail("email", f"contact email found in {os.path.relpath(p, ROOT)}")


def main(ticker):
    ticker = ticker.upper()
    with open(os.path.join(out_dir(ticker), "manifest.json")) as f:
        man = json.load(f)
    with open(os.path.join(out_dir(ticker), "financials.csv")) as f:
        rows = list(csv.DictReader(f))
    check_csv(ticker, man, rows)
    check_brief(ticker, man, rows)
    check_log(man)
    check_no_email()

    lines = [f"# Check report: {ticker}", "",
             f"Result: {'FAIL' if failures else 'PASS'} "
             f"({len(failures)} failures, {len(warnings)} warnings, {len(rows)} CSV rows)", ""]
    lines += ["## Failures", ""] + [f"- {x}" for x in failures] + ([] if failures else ["- none"])
    lines += ["", "## Warnings (not failures, but weaker evidence)", ""]
    lines += [f"- {x}" for x in warnings] + ([] if warnings else ["- none"])
    report = "\n".join(lines) + "\n"
    with open(os.path.join(out_dir(ticker), "check_report.md"), "w") as f:
        f.write(report)
    print(report)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 check.py TICKER"))
