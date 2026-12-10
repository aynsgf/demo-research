"""Run the pipeline for one ticker or for every ticker in tickers.txt.

Usage:
  python3 run_all.py AAPL            one company
  python3 run_all.py --all           every company in tickers.txt
  options: --force    re-download even if no newer filing exists
           --rebuild  regenerate CSV/brief/review/check even if unchanged
           --offline  no network at all: rebuild from existing manifests/cache

For each company:
  1. fetch.py re-downloads only the SEC filing history (one small request).
     If the selected filings' accession numbers match the last manifest and
     their cached files exist, nothing else is downloaded.
  2. extract.py, brief.py, catalysts.py, review.py and check.py are re-run when filings
     changed, outputs are missing, the pipeline code changed, or --rebuild.
  3. output/status.json records, per company: last checked, last changed,
     latest relevant filing date, and the check.py result.

Only fetch.py touches the network (through sec_client.py), and it runs in
this process so the shared rate limiter (2 requests/second) applies across
all companies. A failure for one company is recorded and the batch goes on.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import traceback
from datetime import datetime, timezone

import fetch
from common import ROOT

STEPS = ("extract.py", "brief.py", "catalysts.py", "review.py", "check.py")
CODE_FILES = ("common.py", "extract.py", "brief.py", "catalysts.py", "review.py", "check.py")
STATUS_PATH = os.path.join(ROOT, "output", "status.json")


def read_tickers():
    out = []
    with open(os.path.join(ROOT, "tickers.txt")) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                t, _, sector = line.partition(",")
                out.append((t.strip().upper(), sector.strip() or "Other"))
    return out


def code_version():
    h = hashlib.sha256()
    for name in CODE_FILES:
        with open(os.path.join(ROOT, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:12]


def load_status():
    if os.path.exists(STATUS_PATH):
        with open(STATUS_PATH) as f:
            return json.load(f)
    return {"companies": {}}


def save_status(st):
    os.makedirs(os.path.dirname(STATUS_PATH), exist_ok=True)
    tmp = STATUS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)
    os.replace(tmp, STATUS_PATH)


def check_counts(ticker):
    p = os.path.join(ROOT, "output", ticker, "check_report.md")
    if not os.path.exists(p):
        return None
    m = re.search(r"Result: (PASS|FAIL) \((\d+) failures, (\d+) warnings", open(p).read())
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def process(ticker, sector, prev, version, force, rebuild, offline=False):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry = dict(prev or {})
    entry.update(ticker=ticker, sector=sector)
    if not offline:
        entry["last_checked_utc"] = now
    print(f"\n=== {ticker} ===", flush=True)
    try:
        if offline:
            man = json.load(open(os.path.join(ROOT, "output", ticker, "manifest.json")))
            res = {"status": "offline", "company": man["company"],
                   "latest_filing_date": entry.get("latest_filing_date", "")}
        else:
            res = fetch.main(ticker, force=force)
    except Exception as e:  # recorded, batch continues
        traceback.print_exc()
        entry.update(fetch_status="error", error=f"fetch: {type(e).__name__}: {e}")
        return entry
    entry.update(company=res["company"], fetch_status=res["status"],
                 latest_filing_date=res["latest_filing_date"])
    outputs_missing = check_counts(ticker) is None
    needs_build = (res["status"] == "updated" or outputs_missing or rebuild
                   or entry.get("code_version") != version)
    if not needs_build:
        entry.pop("error", None)
        print(f"{ticker}: outputs up to date")
        return entry
    for step in STEPS:
        rc = subprocess.call([sys.executable, step, ticker], cwd=ROOT)
        if step != "check.py" and rc != 0:
            entry.update(check="NOT RUN", error=f"{step} exited with code {rc}")
            return entry
    counts = check_counts(ticker)
    entry.update(check=counts[0] if counts else "NOT RUN",
                 check_failures=counts[1] if counts else None,
                 check_warnings=counts[2] if counts else None,
                 last_changed_utc=now, code_version=version)
    entry.pop("error", None)
    return entry


def main(argv):
    flags = {a for a in argv if a.startswith("--")}
    names = [a.upper() for a in argv if not a.startswith("--")]
    all_t = read_tickers()
    sectors = dict(all_t)
    if "--all" in flags:
        todo = all_t
    elif names:
        todo = [(t, sectors.get(t, "Other")) for t in names]
    else:
        sys.exit(__doc__)
    version = code_version()
    st = load_status()
    for ticker, sector in todo:
        st["companies"][ticker] = process(ticker, sector, st["companies"].get(ticker),
                                          version, "--force" in flags, "--rebuild" in flags,
                                          "--offline" in flags)
        if "--offline" not in flags:
            st["last_sync_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save_status(st)  # after every company, so a crash loses nothing

    rows = [st["companies"][t] for t, _ in todo]
    print("\n=== summary ===")
    for r in rows:
        print(f"{r['ticker']:<6} fetch={r.get('fetch_status', '?'):<9} check={r.get('check', '?'):<7} "
              f"{r.get('error', '')}")
    bad = [r["ticker"] for r in rows if r.get("error") or r.get("check") != "PASS"]
    print(f"{len(rows) - len(bad)}/{len(rows)} PASS" + (f"; needs attention: {', '.join(bad)}" if bad else ""))
    # Batch mode exits 0 so the workflow still commits results; the workflow
    # fails afterwards if status.json shows problems. Single-ticker mode
    # exits 1 on any problem.
    if "--all" not in flags and bad:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
