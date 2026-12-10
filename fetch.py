"""Step 1: find and download the filings for one ticker.

Usage:  python3 fetch.py AAPL      (needs SEC_CONTACT_EMAIL set)

Downloads (all from sec.gov, all cached and logged):
  - SEC ticker -> CIK map
  - the company's filing history (submissions JSON)
  - latest 10-K and the prior 10-K (for the risk-factor comparison)
  - latest 10-Q and the comparable prior-year 10-Q
  - latest 8-K with Item 2.02 (earnings) and its Exhibit 99.1
  - XBRL "company facts" (machine-readable reported numbers)
Writes output/<TICKER>/manifest.json describing what was found.
Anything that cannot be found is recorded as "not found"; nothing is guessed.
"""
import json
import os
import re
import sys
from datetime import date, datetime, timezone

import sec_client
from common import NOT_FOUND, out_dir

TICKER_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


def _d(s):
    return date.fromisoformat(s)


def recent_filings(sub):
    r = sub["filings"]["recent"]
    rows = []
    for i in range(len(r["form"])):
        rows.append({k: r[k][i] for k in ("form", "filingDate", "reportDate",
                                           "accessionNumber", "primaryDocument",
                                           "items")})
    rows.sort(key=lambda x: x["filingDate"], reverse=True)
    return rows


def doc_entry(role, cik, f, description):
    acc = f["accessionNumber"]
    url = ARCHIVE.format(cik=int(cik), acc_nodash=acc.replace("-", ""),
                         doc=f["primaryDocument"])
    return {"role": role, "description": description, "form": f["form"],
            "filing_date": f["filingDate"], "report_date": f["reportDate"],
            "accession": acc, "url": url}


def not_found(role, description, reason):
    return {"role": role, "description": description, "form": NOT_FOUND,
            "filing_date": NOT_FOUND, "report_date": NOT_FOUND,
            "accession": NOT_FOUND, "url": NOT_FOUND, "reason": reason}


def find_ex991(index_html, cik, acc_nodash):
    """Find the EX-99.1 document in an EDGAR filing index page.

    Only accepts a row whose Type column says EX-99.1 (or EX-99.01).
    Does not guess from file names.
    """
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", index_html, re.S | re.I):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        if len(cells) >= 4 and re.fullmatch(r"EX-99\.0?1", cells[3], re.I):
            m = re.search(r'href="([^"]+)"', row, re.I)
            if m:
                href = m.group(1)
                if href.startswith("/ix?doc="):
                    href = href[len("/ix?doc="):]
                if href.startswith("/"):
                    return "https://www.sec.gov" + href, cells[1]
    return None, None


def main(ticker):
    ticker = ticker.upper()
    run_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    docs = []

    raw, rel = sec_client.fetch(TICKER_URL, note="ticker->CIK map")
    match = [v for v in json.loads(raw).values() if v["ticker"].upper() == ticker]
    if not match:
        sys.exit(f"{ticker}: not found in the SEC ticker list")
    cik = str(match[0]["cik_str"])
    cik10 = cik.zfill(10)
    company = match[0]["title"]
    docs.append({"role": "ticker_map", "description": "SEC ticker to CIK map",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": TICKER_URL, "cache_file": rel})

    url = SUBMISSIONS_URL.format(cik10=cik10)
    raw, rel = sec_client.fetch(url, note="filing history")
    sub = json.loads(raw)
    docs.append({"role": "submissions", "description": "EDGAR filing history",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": url, "cache_file": rel})
    filings = recent_filings(sub)

    tenks = [f for f in filings if f["form"] == "10-K"]
    tenqs = [f for f in filings if f["form"] == "10-Q"]
    eightks = [f for f in filings if f["form"] == "8-K" and "2.02" in f["items"]]

    picks = []
    picks.append(("annual_latest", "Latest 10-K", tenks[0] if tenks else None))
    picks.append(("annual_prior", "Prior 10-K (for risk-factor comparison)",
                  tenks[1] if len(tenks) > 1 else None))
    q_latest = tenqs[0] if tenqs else None
    picks.append(("quarterly_latest", "Latest 10-Q", q_latest))
    q_prior = None
    if q_latest:
        target = _d(q_latest["reportDate"])
        for f in tenqs[1:]:
            gap = (target - _d(f["reportDate"])).days
            if 350 <= gap <= 380:  # same fiscal quarter, one year earlier
                q_prior = f
                break
    picks.append(("quarterly_prior_year",
                  "Comparable prior-year 10-Q (same quarter, one year earlier)",
                  q_prior))

    for role, descr, f in picks:
        if f is None:
            docs.append(not_found(role, descr, "no matching filing in EDGAR history"))
            continue
        e = doc_entry(role, cik, f, descr)
        _, e["cache_file"] = sec_client.fetch(
            e["url"], form=e["form"], filing_date=e["filing_date"],
            accession=e["accession"], note=role)
        docs.append(e)

    # Earnings release: latest 8-K with Item 2.02, Exhibit 99.1
    descr = "Latest earnings release (8-K Item 2.02, Exhibit 99.1)"
    if not eightks:
        docs.append(not_found("earnings_release", descr, "no 8-K with Item 2.02"))
    else:
        f = eightks[0]
        acc = f["accessionNumber"]
        acc_nodash = acc.replace("-", "")
        idx_url = ARCHIVE.format(cik=int(cik), acc_nodash=acc_nodash,
                                 doc=f"{acc}-index.htm")
        raw, rel = sec_client.fetch(idx_url, form="8-K", filing_date=f["filingDate"],
                                    accession=acc, note="8-K filing index")
        docs.append({"role": "earnings_8k_index", "description": "8-K filing index page",
                     "form": "8-K", "filing_date": f["filingDate"],
                     "report_date": f["reportDate"], "accession": acc,
                     "url": idx_url, "cache_file": rel})
        ex_url, ex_desc = find_ex991(raw.decode("utf-8", "replace"), cik, acc_nodash)
        if not ex_url:
            docs.append(not_found("earnings_release", descr,
                                  "latest Item 2.02 8-K has no EX-99.1 in its index"))
        else:
            e = {"role": "earnings_release", "description": descr,
                 "form": "8-K EX-99.1", "filing_date": f["filingDate"],
                 "report_date": f["reportDate"], "accession": acc, "url": ex_url}
            _, e["cache_file"] = sec_client.fetch(
                ex_url, form="8-K EX-99.1", filing_date=f["filingDate"],
                accession=acc, note="earnings release")
            docs.append(e)

    url = FACTS_URL.format(cik10=cik10)
    raw, rel = sec_client.fetch(url, note="XBRL company facts")
    docs.append({"role": "xbrl_companyfacts",
                 "description": "SEC XBRL company facts (all reported values)",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": url, "cache_file": rel})

    manifest = {"ticker": ticker, "company": company, "cik": cik10,
                "fetched_utc": run_utc, "documents": docs}
    path = os.path.join(out_dir(ticker), "manifest.json")
    with open(path, "w") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"{ticker} ({company}, CIK {cik10})")
    for d in docs:
        print(f"  {d['role']:<22} {d['form']:<11} filed {d['filing_date'] or '-':<10} "
              f"{d.get('reason', '')}")
    print(f"wrote {os.path.relpath(path)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 fetch.py TICKER")
    main(sys.argv[1])
