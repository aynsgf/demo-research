"""The ONLY module in this project that talks to the network.

Rules enforced here (see README):
  * Only https URLs on sec.gov or a subdomain of sec.gov are allowed.
    Anything else raises BlockedDomainError *before* any connection is made.
    Redirects are re-checked the same way.
  * Every request carries a User-Agent built from the SEC_CONTACT_EMAIL
    environment variable (SEC fair-access rule). The email is never written
    to disk by this code.
  * At most one request every MIN_INTERVAL seconds (2/second, well under
    the SEC's 10/second limit).
  * Every download is cached under cache/ and logged (URL, form, filing
    date, retrieval time) in logs/retrieval_log.csv. Cached copies are
    reused on later runs, so re-running does not hit the SEC again.
"""
import csv
import hashlib
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ALLOWED_ROOT = "sec.gov"
MIN_INTERVAL = 0.5  # seconds between requests -> at most 2 requests/second
ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(ROOT, "cache")
LOG_PATH = os.path.join(ROOT, "logs", "retrieval_log.csv")
LOG_FIELDS = ["retrieved_utc", "url", "cache_file", "bytes", "from_cache",
              "form", "filing_date", "accession", "note"]

_last_request = 0.0


class BlockedDomainError(Exception):
    """Raised when code tries to reach a host that is not sec.gov."""


def check_url_allowed(url):
    """Raise BlockedDomainError unless url is https on sec.gov (or subdomain)."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https":
        raise BlockedDomainError(f"blocked non-https URL: {url}")
    if parts.username or parts.password:
        raise BlockedDomainError(f"blocked URL with embedded credentials: {url}")
    try:
        port = parts.port
    except ValueError:
        raise BlockedDomainError(f"blocked URL with bad port: {url}")
    if port not in (None, 443):
        raise BlockedDomainError(f"blocked non-standard port: {url}")
    if not (host == ALLOWED_ROOT or host.endswith("." + ALLOWED_ROOT)):
        raise BlockedDomainError(f"blocked non-sec.gov host: {host!r}")
    return url


def _user_agent():
    email = os.environ.get("SEC_CONTACT_EMAIL", "").strip()
    if "@" not in email:
        raise RuntimeError(
            "SEC_CONTACT_EMAIL is not set. The SEC requires a contact email "
            "in the User-Agent. Set it in your shell before running fetch.py.")
    return f"demo-research-brief/0.1 {email}"


class _NoOffsiteRedirect(urllib.request.HTTPRedirectHandler):
    """Re-check the allowlist if the server redirects us somewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url_allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_NoOffsiteRedirect())


def cache_path_for(url):
    parts = urllib.parse.urlsplit(url)
    name = os.path.basename(parts.path) or "index"
    digest = hashlib.sha256(url.encode()).hexdigest()[:10]
    return os.path.join(CACHE_DIR, parts.hostname, f"{digest}_{name}")


def _log(row):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    new = not os.path.exists(LOG_PATH)
    with open(LOG_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in LOG_FIELDS})


def fetch(url, form="", filing_date="", accession="", note="", use_cache=True):
    """Return (bytes, cache_file_path_relative_to_repo).

    The allowlist check is the very first thing that happens; the canary
    test in tests/test_canary.py relies on that.
    """
    global _last_request
    check_url_allowed(url)
    path = cache_path_for(url)
    rel = os.path.relpath(path, ROOT)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if use_cache and os.path.exists(path):
        with open(path, "rb") as f:
            data = f.read()
        _log(dict(retrieved_utc=now, url=url, cache_file=rel, bytes=len(data),
                  from_cache="yes", form=form, filing_date=filing_date,
                  accession=accession, note=note))
        return data, rel
    wait = MIN_INTERVAL - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={
        "User-Agent": _user_agent(), "Accept-Encoding": "identity"})
    try:
        with _opener.open(req, timeout=60) as resp:
            data = resp.read()
    finally:
        _last_request = time.monotonic()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    _log(dict(retrieved_utc=now, url=url, cache_file=rel, bytes=len(data),
              from_cache="no", form=form, filing_date=filing_date,
              accession=accession, note=note))
    return data, rel
