"""Step 1: find and download the filings for one ticker.

Usage:  python3 fetch.py AAPL [--force]   (needs SEC_CONTACT_EMAIL set)

Re-runs only re-download the filing history unless a newer filing appeared.

Downloads (all from sec.gov, all cached and logged):
  - SEC ticker -> CIK map
  - the company's filing history (submissions JSON)
  - latest 10-K and the prior 10-K (for the risk-factor comparison)
  - latest 10-Q and the comparable prior-year 10-Q
  - latest 8-K with Item 2.02 (earnings) and its Exhibit 99.1
  - the 5 most recent 8-Ks (main document, plus the item numbers EDGAR
    lists for each) for the catalyst scan in catalysts.py
  - XBRL "company facts" (machine-readable reported numbers)
Writes output/<TICKER>/manifest.json describing what was found.
Anything that cannot be found is recorded as "not found"; nothing is guessed.
"""
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

import sec_client
from common import NOT_FOUND, out_dir

TICKER_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


def _d(s):
    return date.fromisoformat(s)


def recent_filings(sub):
    return filing_rows(sub["filings"]["recent"])


def filing_rows(r):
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


TICKER_MAP_MAX_AGE_DAYS = 7
MAX_EXTRA_PAGES = 6
SUBMISSIONS_PAGE_URL = "https://data.sec.gov/submissions/{name}"


def _pages_needed(pages, picks, e8k):
    """Older EDGAR history pages worth reading, newest first.

    If the latest 10-K / 10-Q is known, only pages whose date range covers
    the window where its year-earlier counterpart should have been filed
    are read. Otherwise pages are read newest first. Capped at
    MAX_EXTRA_PAGES so a very active filer cannot cause a request storm.
    """
    got = {role: f for role, _, f in picks}
    windows, sequential = [], False
    for latest, prior, lo, hi in (("annual_latest", "annual_prior", 400, 330),
                                  ("quarterly_latest", "quarterly_prior_year", 400, 330)):
        if got[latest] and not got[prior]:
            d = _d(got[latest]["filingDate"])
            windows.append(((d - timedelta(days=lo)).isoformat(), (d - timedelta(days=hi)).isoformat()))
        elif not got[latest]:
            sequential = True
    if not e8k:
        sequential = True
    chosen = []
    for p in pages:  # EDGAR lists pages newest first
        overlaps = any(p["filingFrom"] <= hi and p["filingTo"] >= lo for lo, hi in windows)
        if overlaps or (sequential and len(chosen) < 2):
            chosen.append(p)
    return chosen[:MAX_EXTRA_PAGES]


def select_filings(filings):
    """Pick the filings the brief needs from a newest-first filing list."""
    tenks = [f for f in filings if f["form"] == "10-K"]
    tenqs = [f for f in filings if f["form"] == "10-Q"]
    eightks = [f for f in filings if f["form"] == "8-K" and "2.02" in f["items"]]
    picks = [("annual_latest", "Latest 10-K", tenks[0] if tenks else None),
             ("annual_prior", "Prior 10-K (for risk-factor comparison)",
              tenks[1] if len(tenks) > 1 else None)]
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
                  "Comparable prior-year 10-Q (same quarter, one year earlier)", q_prior))
    return picks, (eightks[0] if eightks else None)


RECENT_8K_COUNT = 5


def recent_8ks(filings):
    """The most recent 8-K / 8-K/A filings, newest first (from EDGAR's list)."""
    return [f for f in filings if f["form"] in ("8-K", "8-K/A")][:RECENT_8K_COUNT]


def _cache_fresh(url, max_age_days):
    path = sec_client.cache_path_for(url)
    return os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age_days * 86400


def _previous_manifest(ticker):
    path = os.path.join(out_dir(ticker), "manifest.json")
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def _cache_complete(man):
    from common import ROOT
    return all(d.get("cache_file") and os.path.exists(os.path.join(ROOT, d["cache_file"]))
               for d in man["documents"] if d["url"] != NOT_FOUND)


def main(ticker, force=False):
    """Fetch filings for one ticker.

    Returns {"status": "updated"|"unchanged", "latest_filing_date": ...}.
    The SEC filing history is always re-downloaded (one small request).
    Everything else is downloaded only if the set of selected filings
    changed (a newer 10-K, 10-Q or earnings 8-K appeared), if a cached file
    is missing, or if force=True.
    """
    ticker = ticker.upper().replace(".", "-")
    run_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    docs = []

    raw, rel = sec_client.fetch(TICKER_URL, note="ticker->CIK map",
                                use_cache=_cache_fresh(TICKER_URL, TICKER_MAP_MAX_AGE_DAYS))
    match = [v for v in json.loads(raw).values() if v["ticker"].upper() == ticker]
    if not match:
        raise LookupError(f"{ticker}: not found in the SEC ticker list")
    cik = str(match[0]["cik_str"])
    cik10 = cik.zfill(10)
    company = match[0]["title"]
    docs.append({"role": "ticker_map", "description": "SEC ticker to CIK map",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": TICKER_URL, "cache_file": rel})

    url = SUBMISSIONS_URL.format(cik10=cik10)
    raw, rel = sec_client.fetch(url, note="filing history", use_cache=False)
    sub = json.loads(raw)
    docs.append({"role": "submissions", "description": "EDGAR filing history",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": url, "cache_file": rel})
    filings = recent_filings(sub)
    picks, e8k = select_filings(filings)
    # Very active filers (e.g. banks issuing structured notes) push older
    # 10-Ks out of the "recent" block. EDGAR keeps them in extra pages.
    pages = sub["filings"].get("files", [])
    for page in _pages_needed(pages, picks, e8k):
        page_url = SUBMISSIONS_PAGE_URL.format(name=page["name"])
        raw, rel = sec_client.fetch(page_url, note="filing history (older page)",
                                    use_cache=_cache_fresh(page_url, 7))
        docs.append({"role": "submissions_page",
                     "description": f"EDGAR filing history, {page['filingFrom']} to {page['filingTo']}",
                     "form": "", "filing_date": "", "report_date": "", "accession": "",
                     "url": page_url, "cache_file": rel})
        filings += filing_rows(json.loads(raw))
        filings.sort(key=lambda x: x["filingDate"], reverse=True)
        picks, e8k = select_filings(filings)
        if all(f for _, _, f in picks) and e8k:
            break
    # Earliest filing in the history we hold. If EDGAR has no extra pages,
    # this is where this registrant's EDGAR history starts.
    history_start = min((f["filingDate"] for f in filings), default=NOT_FOUND) if not pages else ""

    # ---- skip the heavy downloads if nothing new was filed
    selected = {role: (f["accessionNumber"] if f else NOT_FOUND) for role, _, f in picks}
    selected["earnings_release"] = e8k["accessionNumber"] if e8k else NOT_FOUND
    recent = recent_8ks(filings)
    for i in range(RECENT_8K_COUNT):
        selected[f"recent_8k_{i + 1}"] = recent[i]["accessionNumber"] if i < len(recent) else NOT_FOUND
    latest_date = max([f["filingDate"] for _, _, f in picks if f] +
                      ([e8k["filingDate"]] if e8k else []), default=NOT_FOUND)
    prev = _previous_manifest(ticker)
    if prev and not force:
        prev_sel = {d["role"]: d["accession"] for d in prev["documents"]
                    if d["role"] in selected}
        if prev_sel == selected and _cache_complete(prev):
            print(f"{ticker}: no newer filing (latest relevant filing {latest_date}); skipped downloads")
            return {"status": "unchanged", "latest_filing_date": latest_date, "company": company}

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
    if not e8k:
        docs.append(not_found("earnings_release", descr, "no 8-K with Item 2.02"))
    else:
        f = e8k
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
            docs[-1]["accession"] = acc  # keep for change detection
        else:
            e = {"role": "earnings_release", "description": descr,
                 "form": "8-K EX-99.1", "filing_date": f["filingDate"],
                 "report_date": f["reportDate"], "accession": acc, "url": ex_url}
            _, e["cache_file"] = sec_client.fetch(
                ex_url, form="8-K EX-99.1", filing_date=f["filingDate"],
                accession=acc, note="earnings release")
            docs.append(e)

    # The 5 most recent 8-Ks: main document of each, with EDGAR's item list.
    for i in range(RECENT_8K_COUNT):
        role = f"recent_8k_{i + 1}"
        descr = f"Recent 8-K #{i + 1} (main document)"
        if i >= len(recent):
            docs.append(not_found(role, descr, "fewer than 5 8-Ks in EDGAR history"))
            docs[-1]["items"] = NOT_FOUND
            continue
        f = recent[i]
        if not f["primaryDocument"]:
            docs.append(not_found(role, descr, "EDGAR lists no main document for this 8-K"))
            docs[-1].update(accession=f["accessionNumber"], items=f["items"] or NOT_FOUND)
            continue
        e = doc_entry(role, cik, f, descr)
        e["items"] = f["items"] or NOT_FOUND
        _, e["cache_file"] = sec_client.fetch(
            e["url"], form=e["form"], filing_date=e["filing_date"],
            accession=e["accession"], note=f"recent 8-K items {f['items']}")
        docs.append(e)

    # Company facts change whenever anything new is filed: always refresh here.
    url = FACTS_URL.format(cik10=cik10)
    raw, rel = sec_client.fetch(url, note="XBRL company facts", use_cache=False)
    docs.append({"role": "xbrl_companyfacts",
                 "description": "SEC XBRL company facts (all reported values)",
                 "form": "", "filing_date": "", "report_date": "",
                 "accession": "", "url": url, "cache_file": rel})

    manifest = {"ticker": ticker, "company": company, "cik": cik10,
                "fetched_utc": run_utc, "edgar_history_start": history_start,
                "documents": docs}
    path = os.path.join(out_dir(ticker), "manifest.json")
    with open(path, "w") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"{ticker} ({company}, CIK {cik10})")
    for d in docs:
        print(f"  {d['role']:<22} {d['form']:<11} filed {d['filing_date'] or '-':<10} "
              f"{d.get('reason', '')}")
    print(f"wrote {os.path.relpath(path)}")
    return {"status": "updated", "latest_filing_date": latest_date, "company": company}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("usage: python3 fetch.py TICKER [--force]")
    try:
        main(args[0], force="--force" in sys.argv)
    except LookupError as e:
        sys.exit(str(e))
