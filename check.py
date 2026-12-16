"""Step 5: traceability checks. Exits with status 1 if anything fails.

  1. CSV rows: every XBRL value exists in the cached SEC XBRL file; every
     snippet is found verbatim in its cached source file and carries the
     row's value; every computed row recomputes; every source URL is in
     the manifest.
  2. Brief: every number outside quotes/Sources matches a CSV row cited on
     the same line; every date matches a cited row or source; every quote
     (> line) is verbatim in its cited source; every [R#]/[S#] resolves;
     every factual line carries a citation; no investment-view wording.
  3. Catalysts (catalysts.json): every snippet is verbatim in its cached SEC
     file; every URL, accession and date matches the manifest; every 8-K
     item is listed for that accession in the cached EDGAR filing history;
     every tracked item in the 5 recent 8-Ks has a signal; every score is
     re-derived here from the item number and the snippet; the Item 1A
     surge flag matches risk_factor_changes.json; the composite is the max.
  3a. The "8-Ks scanned" list: it matches the manifest field for field, and
     every form, date and item list is confirmed against the cached EDGAR
     filing history, so a lie copied into both pipeline files is still
     caught. The filings are the most recent 8-Ks with none skipped, none
     listed twice, and each URL belongs to the accession beside it.
  4. Retrieval log: every downloaded source is logged and its cache file exists.
  5. If SEC_CONTACT_EMAIL is set: the email appears in no file in the repo.

Deliberately does not import brief.py, extract.py or catalysts.py, and does
not use their number formatting or scoring code, so it checks their output
independently.
"""
import csv
import difflib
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

# How many recent 8-Ks the brief claims to cover. Written out here rather than
# imported from fetch.py, so a change there has to be made deliberately in
# both places instead of silently agreeing with itself.
RECENT_8K_EXPECTED = 5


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


# --------------------------------------------------------------- catalysts
# Independent restatement of the catalyst scoring rules (see catalysts.py).
CAT_FIXED = {"1.01": 9, "2.01": 9, "2.03": 7, "4.02": 10}
CAT_ITEMS = set(CAT_FIXED) | {"5.02", "4.01"}
SURGE_MIN, SURGE_OVERLAP, SURGE_WORDS = 5, 0.25, 25
_EXEC = re.compile(r"\b((?i:chief (?:executive|financial|operating) officer)|CEO|CFO|COO)\b")
_BOARD = re.compile(r"\b(director|board of directors|executive chair\w*|chair\w*)\b", re.I)
_DEPART = re.compile(r"\b(resign\w*|depart\w*|terminat\w*|step(?:s|ped|ping)? down|"
                     r"not (?:to )?stand for re-?election)\b", re.I)
_COND = re.compile(r"\b(in the event|upon (?:a |an |any |his |her |such |the )?(?:qualifying |involuntary )?"
                   r"terminat\w*|severance|change (?:of|in) control|if (?:he|she|his|her|the executive)\b)", re.I)
_LEAVES_BOARD = re.compile(r"\b(?:resign\w*|depart\w*|step(?:s|ped|ping)? down) (?:from|as a member of) "
                           r"(?:the|its|our) Board\b|\bresign\w* as a director\b", re.I)
_RETIRE = re.compile(r"\bretir\w*", re.I)
_APPOINT = re.compile(r"\b(appoint\w*|elect\w*|named|promot\w*|succeed\w*)\b", re.I)


_EXEC_OF = re.compile(r"(?:(?i:chief (?:executive|financial|operating) officer)|CEO|CFO|COO)"
                      r"(?:\s+(?:of|at)\s+(?:(?i:the|our|its)\s+)?([A-Z][\w&.’'\-]*(?:\s+[A-Z][\w&.’'\-]*)*))?")
_UNIT = re.compile(r"^\s*(?:subsidiar\w*|spin[- ]?off|spun[- ]off|division|business unit|segment|business)\b", re.I)
_BOARD_TARGET = re.compile(r"\b(?:as an? (?:independent |non-executive )?director|to (?:serve on|join) (?:the|its|our) "
                           r"Board|to serve as an? (?:independent )?director|(?:retire|step down) from (?:the|its|our) Board)\b", re.I)
_GENERIC = {"inc", "incorporated", "corp", "corporation", "co", "company", "the", "plc", "ltd", "holdings",
            "group", "international", "registrant", "and", "&", "board", "directors", "s"}
_AUD = re.compile(r"\b(dismiss\w*|resign\w*|declin\w* to stand for re-?(?:election|appointment)|disagreements?)\b", re.I)
_NEG = re.compile(r"\b(no|not|nor|neither|without)\b", re.I)


def _core(name):
    return set(re.findall(r"[a-z0-9]+", name.lower().replace("’", "'"))) - _GENERIC


def scope_of(s, company):
    found = []
    for m in _EXEC_OF.finditer(s):
        ent = m.group(1)
        parent = not ent or (not _UNIT.match(s[m.end():]) and _core(ent) <= _core(company))
        found.append(parent)
    return "parent_c_suite" if any(found) or not found else "subsidiary_or_spinoff"


def score_502(s, company):
    """(subtype, score, scope) under the published Item 5.02 rules."""
    role = _EXEC.search(s) or _BOARD.search(s)
    if _LEAVES_BOARD.search(s) and not _COND.search(s):
        return "board_departure", 5, "board"
    if _DEPART.search(s) and _EXEC.search(s) and not _COND.search(s):
        sub, sc = "csuite_departure", 8
    elif _DEPART.search(s) and _BOARD.search(s) and not _COND.search(s):
        return "board_departure", 5, "board"
    elif _RETIRE.search(s) and role:
        sub, sc = "retirement", 5
    elif _APPOINT.search(s) and role:
        sub, sc = "appointment", 5
    else:
        return "other_502", 3, "n/a"
    if sub != "csuite_departure" and (_BOARD_TARGET.search(s) or not _EXEC.search(s)):
        return sub, sc, "board"
    scope = scope_of(s, company)
    return sub, ({8: 5, 5: 3}[sc] if scope == "subsidiary_or_spinoff" else sc), scope


def auditor_severe(s):
    for m in _AUD.finditer(s):
        if m.group(1).lower().startswith("disagreement") and _NEG.search(s[max(0, m.start() - 60):m.start()]):
            continue
        return True
    return False


def edgar_filings(man):
    """Read the cached EDGAR filing history.

    Returns (by_accession, eight_ks) where by_accession maps an accession to
    {form, filing_date, items} and eight_ks is every 8-K and 8-K/A in the
    order EDGAR listed them, newest first. This is the only independent
    record of what the company actually filed, so everything that claims to
    describe a filing is checked against it rather than against the manifest.
    """
    by_acc, eight_ks = {}, []
    for d in man["documents"]:
        if d["role"] not in ("submissions", "submissions_page") or not d.get("cache_file"):
            continue
        j = json.loads(read_cached(d["cache_file"]))
        r = j["filings"]["recent"] if "filings" in j else j
        for acc, items, form, date in zip(r["accessionNumber"], r["items"], r["form"], r["filingDate"]):
            by_acc[acc] = {"form": form, "filing_date": date,
                           "items": {x.strip() for x in items.split(",") if x.strip()}}
            if form in ("8-K", "8-K/A"):
                eight_ks.append(acc)
    return by_acc, eight_ks


def edgar_items(man):
    """accession -> set of 8-K items, read from the cached EDGAR filing history."""
    return {acc: v["items"] for acc, v in edgar_filings(man)[0].items()}


# ------------------------------------------------------- the 8-Ks scanned
def check_scanned(cat, man):
    """Verify the "8-Ks scanned" list.

    It is a claim about coverage -- these filings, these dates, these item
    numbers, and no others -- and the brief and the site both print it. The
    signals above are checked one by one, but a signal can only be wrong
    about a filing that is listed; this list is what says which filings were
    looked at in the first place. So check that it matches the manifest, that
    every field matches the cached EDGAR history, and that it really is the
    most recent 8-Ks, with none quietly skipped.
    """
    scanned = cat.get("scanned_8ks")
    if not isinstance(scanned, list):
        fail("scanned", "scanned_8ks is missing or is not a list")
        return
    recent = [d for d in man["documents"] if d["role"].startswith("recent_8k_")]
    by_acc, eight_ks = edgar_filings(man)

    roles, want_roles = [x.get("role") for x in scanned], [d["role"] for d in recent]
    if roles != want_roles:
        fail("scanned", f"scanned_8ks lists {roles}, the manifest has {want_roles}")
        return

    for x, d in zip(scanned, recent):
        role = x.get("role")
        # 1. a straight copy of the manifest row, field for field
        for k in ("form", "filing_date", "accession", "url"):
            if x.get(k) != d.get(k):
                fail("scanned", f"{role}: {k} {x.get(k)!r} does not match the manifest's {d.get(k)!r}")
        if x.get("items") != d.get("items", NOT_FOUND):
            fail("scanned", f"{role}: items {x.get('items')!r} does not match the manifest's "
                            f"{d.get('items', NOT_FOUND)!r}")
        acc = x.get("accession")
        if acc == NOT_FOUND or x.get("url") == NOT_FOUND:
            continue                      # a gap the manifest already records
        # 2. the filing exists in the cached EDGAR history, and says the same things
        real = by_acc.get(acc)
        if not real:
            fail("scanned", f"{role}: accession {acc} is not in the cached EDGAR filing history")
            continue
        if x.get("form") != real["form"]:
            fail("scanned", f"{role}: form {x.get('form')!r} but EDGAR lists {real['form']!r} for {acc}")
        if x.get("filing_date") != real["filing_date"]:
            fail("scanned", f"{role}: filed {x.get('filing_date')!r} but EDGAR lists "
                            f"{real['filing_date']!r} for {acc}")
        claimed = {i.strip() for i in str(x.get("items", "")).split(",") if i.strip()} - {NOT_FOUND}
        if claimed != real["items"]:
            fail("scanned", f"{role}: items {sorted(claimed)} but EDGAR lists "
                            f"{sorted(real['items'])} for {acc}")
        # 3. the URL points at that filing and nowhere else
        if not x["url"].startswith("https://www.sec.gov/"):
            fail("scanned", f"{role}: url is not on www.sec.gov: {x['url']}")
        elif acc.replace("-", "") not in x["url"]:
            fail("scanned", f"{role}: url does not belong to accession {acc}: {x['url']}")

    # 4. no filing counted twice
    accs = [x.get("accession") for x in scanned if x.get("accession") != NOT_FOUND]
    if len(set(accs)) != len(accs):
        fail("scanned", f"the same filing is listed more than once: {accs}")

    # 5. these are the most recent 8-Ks, with none skipped. Rather than assume
    #    a fixed count, require that every 8-K newer than the oldest one scanned
    #    was scanned too -- which is the same thing, and stays right when two
    #    filings share the cutoff date.
    if not accs:
        return
    dates = [by_acc[a]["filing_date"] for a in accs if a in by_acc]
    if not dates:
        return
    oldest = min(dates)
    for a in eight_ks:
        if by_acc[a]["filing_date"] > oldest and a not in accs:
            fail("scanned", f"8-K {a} filed {by_acc[a]['filing_date']} is more recent than the oldest "
                            f"filing scanned ({oldest}) but was left out")
    if len(accs) < min(RECENT_8K_EXPECTED, len(eight_ks)):
        fail("scanned", f"only {len(accs)} 8-Ks scanned; EDGAR has {len(eight_ks)} and the brief "
                        f"claims the {RECENT_8K_EXPECTED} most recent")


def near_same(a, b):
    """Independent copy of the duplicate rule: same text, one inside the other, or similarity >= 0.9."""
    a, b = " ".join(a.lower().split()), " ".join(b.lower().split())
    return a == b or a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def check_catalysts(ticker, man):
    path = os.path.join(out_dir(ticker), "catalysts.json")
    if not os.path.exists(path):
        fail("catalysts", "catalysts.json missing")
        return 0
    cat = json.load(open(path))
    sigs = cat.get("signals", [])
    docs = {d["role"]: d for d in man["documents"]}
    recent = [d for d in man["documents"] if d["role"].startswith("recent_8k_")]
    by_url = {d["url"]: d for d in recent}
    listed = edgar_items(man)
    check_scanned(cat, man)
    ids = [x.get("id") for x in sigs]
    if ids != [f"C{n}" for n in range(1, len(sigs) + 1)]:
        fail("catalysts", f"signal ids are not C1..C{len(sigs)} in order: {ids}")
    seen = set()

    def verify_8k(cid, x):
        d = by_url.get(x["url"])
        if not d:
            fail("catalysts", f"{cid}: URL is not one of the 5 recent 8-Ks in the manifest")
            return
        for k in ("accession", "filing_date", "form", "cache_file"):
            if x.get(k) != d.get(k):
                fail("catalysts", f"{cid}: {k} {x.get(k)!r} does not match manifest {d.get(k)!r}")
        if x["item"] not in listed.get(x["accession"], set()):
            fail("catalysts", f"{cid}: Item {x['item']} is not listed for {x['accession']} in the cached EDGAR history")
        seen.add((x["accession"], x["item"]))
        if x["item"] == "5.02":
            want = score_502(x["snippet"], man["company"]) if x["snippet"] != NOT_FOUND \
                else (x["subtype"], None, "n/a")
        elif x["item"] == "4.01":
            sev = x["snippet"] != NOT_FOUND and auditor_severe(x["snippet"])
            want = ("auditor_dismissal", 10, "n/a") if sev else ("auditor_rotation", 4, "n/a")
            if not sev and any(auditor_severe(t) for t in re.split(r"(?<=[.!?])\s+", flat(x["cache_file"]))):
                warnings.append(f"{cid}: routine auditor change, but dismissal/resignation/disagreement wording "
                                "appears elsewhere in the 8-K: read it")
        else:
            want = (x["subtype"], CAT_FIXED.get(x["item"]), "n/a")
        if (x["subtype"], x["score"], x.get("scope")) != want:
            fail("catalysts", f"{cid}: {x['subtype']}/{x['score']}/{x.get('scope')} but the rules give "
                              f"{want[0]}/{want[1]}/{want[2]}")
        verify_quote(cid, x)

    def verify_quote(cid, x):
        if x["snippet"] == NOT_FOUND:
            warnings.append(f"{cid}: no evidence sentence found in the filing (score from the item number only)")
        elif not x.get("cache_file") or normalize_ws(x["snippet"]) not in flat(x["cache_file"]):
            fail("catalysts", f"{cid}: snippet not found verbatim in {x.get('cache_file')}")

    for x in sigs:
        cid = x.get("id", "?")
        if BANNED.search(" ".join([x.get("event_type", ""), x["playbook"].get("group", "")] + x["playbook"].get("actions", []))):
            fail("catalysts", f"{cid}: investment-view wording in label or playbook")
        if not x["playbook"].get("group") or not x["playbook"].get("actions"):
            fail("catalysts", f"{cid}: playbook missing")
        if x["source"] == "8-K":
            verify_8k(cid, x)
            for a in x.get("also", []):  # merged duplicates: same date, same or nearly the same quote
                verify_8k(f"{cid} (also Item {a.get('item')})", a)
                if a.get("filing_date") != x["filing_date"] or a["snippet"] == NOT_FOUND \
                        or x["snippet"] == NOT_FOUND or not near_same(a["snippet"], x["snippet"]):
                    fail("catalysts", f"{cid}: merged Item {a.get('item')} is not a same-date near-identical quote")
                if (a["score"] or 0) > (x["score"] or 0):
                    fail("catalysts", f"{cid}: merged Item {a.get('item')} scores higher than the card it is merged into")
        elif x["source"] == "10-K Item 1A":
            k10 = docs.get("annual_latest", {})
            if x["url"] != k10.get("url") or x.get("cache_file") != k10.get("cache_file"):
                fail("catalysts", f"{cid}: Item 1A signal does not point at the latest 10-K in the manifest")
            if x["score"] != 6 or x["subtype"] != "risk_surge":
                fail("catalysts", f"{cid}: Item 1A surge must be risk_surge/6")
            verify_quote(cid, x)
        else:
            fail("catalysts", f"{cid}: unknown source {x['source']!r}")
    # no two remaining 8-K cards repeat the same quote on the same filing date
    eight = [x for x in sigs if x["source"] == "8-K" and x["snippet"] != NOT_FOUND]
    for i, x in enumerate(eight):
        for y in eight[i + 1:]:
            if x["filing_date"] == y["filing_date"] and near_same(x["snippet"], y["snippet"]):
                fail("catalysts", f"{x['id']} and {y['id']}: same-date near-identical quotes were not merged")
    # completeness: every tracked item in the recent 8-Ks has a signal
    for d in recent:
        if d["url"] == NOT_FOUND:
            continue
        for item in listed.get(d["accession"], set()) & CAT_ITEMS:
            if (d["accession"], item) not in seen:
                fail("catalysts", f"{d['role']}: Item {item} in {d['accession']} has no catalyst signal")
    # Item 1A surge matches the risk comparison
    rp = os.path.join(out_dir(ticker), "risk_factor_changes.json")
    surge = [x for x in sigs if x["source"] == "10-K Item 1A"]
    if os.path.exists(rp):
        risk = json.load(open(rp))
        n_new = sum(1 for i in risk["items"] if i["change"] == "new" and i["score"] < SURGE_OVERLAP
                    and len(re.findall(r"[A-Za-z]{2,}", i["latest"])) >= SURGE_WORDS)
        if (n_new >= SURGE_MIN) != bool(surge) or len(surge) > 1:
            fail("catalysts", f"Item 1A surge flag inconsistent: {n_new} new paragraphs, {len(surge)} surge signals")
        if surge and surge[0].get("new_paragraphs") != n_new:
            fail("catalysts", f"Item 1A surge says {surge[0].get('new_paragraphs')} genuinely new paragraphs, "
                              f"the comparison has {n_new}")
    elif surge:
        fail("catalysts", "Item 1A surge signal without a risk-factor comparison")
    # composite = highest single score on the 0-10 scale (0 if none), over every signal incl. merged ones
    scores = [y["score"] for x in sigs for y in [x] + x.get("also", []) if y["score"] is not None]
    if any(not (isinstance(v, int) and 0 <= v <= 10) for v in scores):
        fail("catalysts", f"a signal score is outside the 0-10 scale: {scores}")
    comp = cat.get("composite_score")
    if comp != (max(scores) if scores else 0) or not (isinstance(comp, int) and 0 <= comp <= 10):
        fail("catalysts", f"composite {comp} is not the highest signal score on the 0-10 scale")
    return len(sigs)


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
    n_cat = check_catalysts(ticker, man)
    check_log(man)
    check_no_email()

    lines = [f"# Check report: {ticker}", "",
             f"Result: {'FAIL' if failures else 'PASS'} "
             f"({len(failures)} failures, {len(warnings)} warnings, {len(rows)} CSV rows, {n_cat} catalyst signals)", ""]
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
