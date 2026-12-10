"""Shared helpers: paths, HTML-to-text, section finding, number display.

No network access here. Everything works on cached files.
"""
import json
import os
import re
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))
NOT_FOUND = "not found"


def out_dir(ticker):
    d = os.path.join(ROOT, "output", ticker.upper())
    os.makedirs(d, exist_ok=True)
    return d


def load_manifest(ticker):
    with open(os.path.join(out_dir(ticker), "manifest.json")) as f:
        return json.load(f)


def read_cached(rel_path):
    with open(os.path.join(ROOT, rel_path), "rb") as f:
        return f.read()


def read_cached_text(rel_path):
    return read_cached(rel_path).decode("utf-8", errors="replace")


# ---------------------------------------------------------------- HTML -> text

_BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5",
               "h6", "table", "ul", "ol", "section", "article", "hr"}
_SKIP_TAGS = {"script", "style", "head", "title", "ix:header"}


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self.skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def normalize_ws(s):
    """Collapse all whitespace (including non-breaking spaces) to one space."""
    return re.sub(r"\s+", " ", s.replace("\xa0", " ").replace("​", "")).strip()


def html_to_lines(html):
    """Return the document as a list of non-empty, whitespace-normalised lines.

    Each line is roughly one paragraph / table row of the original filing.
    """
    p = _TextParser()
    p.feed(html)
    p.close()
    lines = [normalize_ws(x) for x in "".join(p.parts).split("\n")]
    return [x for x in lines if x]


def html_to_flat_text(html):
    """Whole document as one whitespace-normalised string.

    check.py uses exactly this to confirm that quotes/snippets are verbatim.
    """
    return normalize_ws(" ".join(html_to_lines(html)))


def find_section(lines, start_re, end_re):
    """Return the lines of the longest block that starts at a line matching
    start_re and ends before the next line matching end_re.

    'Longest' skips the table of contents, where the same headings appear
    close together. Returns [] if not found.
    """
    s_re, e_re = re.compile(start_re, re.I), re.compile(end_re, re.I)
    best = []
    for i, line in enumerate(lines):
        if s_re.search(line):
            for j in range(i + 1, len(lines)):
                if e_re.search(lines[j]):
                    if j - i > len(best):
                        best = lines[i + 1:j]
                    break
    return best


def word_count(s):
    return len(re.findall(r"[A-Za-z]{2,}", s))


def first_sentences(paragraph, max_chars=350):
    """Verbatim prefix of a paragraph: whole sentences up to max_chars.

    Returns (quote, truncated_flag). The quote is always an exact prefix.
    """
    if len(paragraph) <= max_chars:
        return paragraph, False
    cut = -1
    for m in re.finditer(r"[.;:] ", paragraph):
        if m.end() <= max_chars:
            cut = m.end() - 1
    if cut < 60:
        cut = paragraph.rfind(" ", 0, max_chars)
    return paragraph[:cut].rstrip(), True


# -------------------------------------------------------- number display rules
# Display rules shared by brief.py. check.py does NOT use these functions:
# it independently parses the numbers out of brief.md and compares them to
# the CSV values, so a formatting bug would be caught rather than hidden.

UNIT_SCALE = {"USD": 1, "USD millions": 1e6, "USD billions": 1e9,
              "USD/shares": 1, "shares": 1, "percent": 1}


def display_value(value, units):
    if value == NOT_FOUND or value == "" or value is None:
        return NOT_FOUND
    v = float(value)
    neg = "-" if v < 0 else ""
    if units == "USD":
        return f"{neg}${abs(v) / 1e6:,.0f} million"
    if units == "USD millions":
        return f"{neg}${abs(v):,.1f} million"
    if units == "USD billions":
        return f"{neg}${abs(v):,.1f} billion"
    if units == "USD/shares":
        return f"{neg}${abs(v):,.2f}"
    if units == "shares":
        return f"{v / 1e6:,.1f} million shares"
    if units == "percent":
        return f"{v:+.1f}%"
    return f"{v:,}"
