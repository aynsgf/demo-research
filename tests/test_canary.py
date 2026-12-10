"""Canary test: the code must refuse to contact anything that is not sec.gov.

Run:  python3 -m unittest discover -s tests -v
Needs no network and no SEC_CONTACT_EMAIL. Any real connection attempt
would make the test fail, because socket connections are patched to explode.
"""
import ast
import os
import socket
import sys
import unittest
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sec_client  # noqa: E402


def _explode(*a, **k):
    raise AssertionError("a network connection was attempted")


BLOCKED = [
    "https://example.com/",
    "https://www.google.com/search?q=AAPL",
    "https://sec.gov.evil.com/files/company_tickers.json",   # look-alike suffix
    "https://evilsec.gov/",                                   # no dot before sec.gov
    "https://www.sec.gov@evil.com/",                          # credentials trick
    "http://www.sec.gov/files/company_tickers.json",          # not https
    "https://www.sec.gov:8443/",                              # odd port
    "ftp://www.sec.gov/",
]
ALLOWED = [
    "https://www.sec.gov/files/company_tickers.json",
    "https://data.sec.gov/submissions/CIK0000320193.json",
    "https://sec.gov/",
]


class CanaryTest(unittest.TestCase):
    def test_non_sec_requests_are_blocked_before_any_connection(self):
        with mock.patch.object(socket, "create_connection", _explode), \
             mock.patch.object(socket.socket, "connect", _explode), \
             mock.patch.dict(os.environ, {"SEC_CONTACT_EMAIL": "canary@test.invalid"}):
            for url in BLOCKED:
                with self.subTest(url=url):
                    with self.assertRaises(sec_client.BlockedDomainError):
                        sec_client.fetch(url, use_cache=False)

    def test_control_trap_fires_for_allowed_host(self):
        """Control: for a sec.gov URL the code DOES try to connect, and the
        trap catches it. Proves the blocked cases above stop before the
        network rather than passing because the trap is broken."""
        with mock.patch.object(socket, "create_connection", _explode), \
             mock.patch.object(socket.socket, "connect", _explode), \
             mock.patch.object(sec_client, "_log", lambda row: None), \
             mock.patch.object(sec_client, "cache_path_for",
                               lambda url: os.path.join(ROOT, "cache", "_canary_never_written")), \
             mock.patch.dict(os.environ, {"SEC_CONTACT_EMAIL": "canary@test.invalid"}):
            with self.assertRaises(AssertionError):
                sec_client.fetch("https://www.sec.gov/canary-control", use_cache=False)

    def test_sec_hosts_pass_the_allowlist(self):
        for url in ALLOWED:
            with self.subTest(url=url):
                self.assertEqual(sec_client.check_url_allowed(url), url)

    def test_redirect_to_other_domain_is_blocked(self):
        handler = sec_client._NoOffsiteRedirect()
        req = urllib.request.Request("https://www.sec.gov/x")
        with self.assertRaises(sec_client.BlockedDomainError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://example.com/")

    def test_no_other_module_does_networking(self):
        """Only sec_client.py may import networking libraries."""
        net = {"urllib.request", "http.client", "socket", "requests", "httpx",
               "urllib3", "aiohttp", "ftplib", "smtplib"}
        for name in os.listdir(ROOT):
            # app.py is the read-only dashboard; it is checked separately below
            if not name.endswith(".py") or name in ("sec_client.py", "app.py"):
                continue
            with open(os.path.join(ROOT, name)) as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
                for m in mods:
                    self.assertNotIn(m, net, f"{name} imports {m}")


    def test_dashboard_sends_nothing(self):
        """Streamlit telemetry must be off, and app.py must not import
        networking libraries or reference any URL other than sec.gov."""
        import re
        cfg = open(os.path.join(ROOT, ".streamlit", "config.toml")).read()
        self.assertRegex(cfg, r"gatherUsageStats\s*=\s*false")
        path = os.path.join(ROOT, "app.py")
        if not os.path.exists(path):
            self.skipTest("app.py not present")
        src = open(path).read()
        for mod in ("requests", "httpx", "urllib.request", "http.client", "socket", "sec_client"):
            self.assertNotRegex(src, rf"^\s*(import|from)\s+{re.escape(mod)}\b", mod)
        for host in re.findall(r"https?://([A-Za-z0-9.-]+)", src):
            self.assertTrue(host == "sec.gov" or host.endswith(".sec.gov"), host)


if __name__ == "__main__":
    unittest.main()
