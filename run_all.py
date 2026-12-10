"""Run the whole pipeline for one ticker: fetch -> extract -> brief -> review -> check.

Usage:  python3 run_all.py AAPL     (fetch needs SEC_CONTACT_EMAIL set;
                                     re-runs use the cache)
"""
import subprocess
import sys

ticker = sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 run_all.py TICKER")
for step in ("fetch.py", "extract.py", "brief.py", "review.py", "check.py"):
    print(f"\n=== {step} {ticker} ===", flush=True)
    rc = subprocess.call([sys.executable, step, ticker])
    if rc:
        sys.exit(f"{step} failed (exit code {rc})")
