"""Step 3b: rule-based event catalysts and IB coverage playbook.

Usage:  python3 catalysts.py AAPL      (after fetch.py, extract.py, brief.py)

Writes output/<TICKER>/catalysts.json. Every signal comes from one of:
  - an 8-K among the company's 5 most recent (item numbers as listed by
    EDGAR in the filing history; snippet = verbatim sentence from the 8-K's
    main document), or
  - the Item 1A comparison brief.py wrote (risk_factor_changes.json), when
    the latest 10-K has 3 or more paragraphs labelled "new".

Nothing here is a model or a guess. Scores and playbooks are a fixed table
(RULES below): the same filings always give the same output. check.py
re-derives every score from the snippet and item number, and checks every
snippet word-for-word against the cached SEC file.

Scores are a triage ordering for a coverage team, not a credit rating,
an investment view or a prediction.
"""
import json
import os
import re
import sys

from common import NOT_FOUND, html_to_flat_text, load_manifest, out_dir, read_cached_text, word_count

# 8-K items scanned, with their fixed score. Item 5.02 is scored per sentence.
ITEMS = {
    "5.02": ("leadership", "C-Suite / Board Change", None),
    "1.01": ("agreement", "Material Definitive Agreement (M&A / Material Agreement)", 9),
    "2.01": ("acquisition", "Completed Acquisition or Disposition (M&A)", 9),
    "2.03": ("debt", "New Debt / Direct Financial Obligation", 7),
    "4.01": ("auditor", "Auditor Change", None),
    "4.02": ("restatement", "Non-Reliance / Restatement (Governance / Credit Alert)", 10),
}
# Item 1A surge: count only paragraphs that are genuinely new, i.e. labelled
# "new" by brief.py AND sharing under 25% of their words with every prior-year
# paragraph AND at least 25 words long (short bullet fragments overlap little
# by chance). 5 or more such paragraphs -> score 6.
RISK_SURGE_MIN_NEW = 5
RISK_SURGE_MAX_OVERLAP = 0.25
RISK_SURGE_MIN_WORDS = 25
RISK_SURGE_SCORE = 6

# Item 4.01: dismissal / resignation / declined re-election / a disagreement
# that is not negated ("there were no disagreements") -> 10; otherwise a
# routine auditor change -> 4.
AUDITOR_SEVERE = r"\b(dismiss\w*|resign\w*|declin\w* to stand for re-?(?:election|appointment)|disagreements?)\b"
NEGATION = r"\b(no|not|nor|neither|without)\b"
AUDITOR_SEVERE_SCORE, AUDITOR_ROUTINE_SCORE = 10, 4

# One short label per subtype (shown on the dashboard card).
LABELS = {
    "csuite_departure": "CEO / CFO / COO departure", "board_departure": "Director leaves the board",
    "retirement": "Planned retirement", "appointment": "Appointment / election",
    "other_502": "Other officer or pay change (Item 5.02)", "leadership": "Item 5.02 change (text not found)",
    "agreement": "Material agreement", "acquisition": "Acquisition / disposition completed",
    "debt": "New debt obligation", "auditor_dismissal": "Auditor dismissed or resigned",
    "auditor_rotation": "Auditor change (routine)", "restatement": "Restatement / non-reliance",
    "risk_surge": "Item 1A new-risk surge",
}

# Official 8-K item titles: stripped from the start of a section so the title
# itself is never picked as the evidence sentence.
TITLES = {
    "5.02": r"Departures? of Directors or (?:Certain|Principal) Officers(?:;?\s*Election of Directors)?"
            r"(?:;?\s*Appointment of (?:Certain|Principal) Officers)?(?:;?\s*Compensatory Arrangements? of Certain Officers)?\.?",
    "1.01": r"Entry into a Material Definitive Agreement\.?",
    "2.01": r"Completion of (?:Material )?Acquisition or Disposition of Assets\.?",
    "2.03": r"Creation of a Direct Financial Obligation.{0,120}?Registrant\.?",
    "4.01": r"Changes? in Registrant.s Certifying Accountant\.?",
    "4.02": r"Non-Reliance on Previously Issued Financial Statements.{0,120}?Review\.?",
}
# Sentence must contain one of these to be used as evidence for the item.
KEYWORDS = {
    "1.01": r"\b(entered into|agreement|merger|acquir\w*|amendment)\b",
    "2.01": r"\b(complet\w*|consummat\w*|acqui\w*|merger|dispos\w*|divest\w*|sale|spin[- ]?off|separation)\b",
    "2.03": r"\b(credit|notes?|facility|indenture|loan|borrow\w*|debt|obligation|debentures?)\b",
    "4.01": r"\b(dismiss\w*|engag\w*|appoint\w*|accountant|auditor|resign\w*|declin\w*)\b",
    "4.02": r"\b(no longer be relied|restat\w*|non-reliance|error)\b",
}

# Item 5.02 sentence rules, applied in order; first match wins.
ROLE_EXEC = r"\b((?i:chief (?:executive|financial|operating) officer)|CEO|CFO|COO)\b"
ROLE_BOARD = r"\b(director|board of directors|executive chair\w*|chair\w*)\b"
DEPART = r"\b(resign\w*|depart\w*|terminat\w*|step(?:s|ped|ping)? down|not (?:to )?stand for re-?election)\b"
# Conditional compensation wording ("upon termination of employment ...") is not a departure.
CONDITIONAL = (r"\b(in the event|upon (?:a |an |any |his |her |such |the )?(?:qualifying |involuntary )?"
               r"terminat\w*|severance|change (?:of|in) control|if (?:he|she|his|her|the executive)\b)")
RETIRE = r"\bretir\w*"
APPOINT = r"\b(appoint\w*|elect\w*|named|promot\w*|succeed\w*)\b"
# Leaving the board (even if the sentence also mentions a CEO title elsewhere) is a board departure.
LEAVES_BOARD = r"\b(?:resign\w*|depart\w*|step(?:s|ped|ping)? down) (?:from|as a member of) (?:the|its|our) Board\b|\bresign\w* as a director\b"
RULES_502 = [
    # (subtype, score, rule text, test)
    ("board_departure", 5, "leaves the board (resigns from the Board / as a director)",
     lambda s: re.search(LEAVES_BOARD, s, re.I) and not re.search(CONDITIONAL, s, re.I)),
    ("csuite_departure", 8, "departure word + CEO/CFO/COO in the same sentence (not conditional pay terms)",
     lambda s: re.search(DEPART, s, re.I) and re.search(ROLE_EXEC, s) and not re.search(CONDITIONAL, s, re.I)),
    ("board_departure", 5, "departure word + director in the same sentence (not conditional pay terms)",
     lambda s: re.search(DEPART, s, re.I) and re.search(ROLE_BOARD, s, re.I) and not re.search(CONDITIONAL, s, re.I)),
    ("retirement", 5, "retirement of an officer or director",
     lambda s: re.search(RETIRE, s, re.I) and (re.search(ROLE_EXEC, s) or re.search(ROLE_BOARD, s, re.I))),
    ("appointment", 5, "appointment / election of an officer or director",
     lambda s: re.search(APPOINT, s, re.I) and (re.search(ROLE_EXEC, s) or re.search(ROLE_BOARD, s, re.I))),
]
OTHER_502 = ("other_502", 3, "Item 5.02 filed; no CEO/CFO/COO or director departure, retirement or "
                             "appointment sentence found (e.g. other officers or compensation terms)")

# Fixed playbooks: which banking group acts and what it does. Template text,
# not derived from the filing.
# Leadership changes at a subsidiary / spin-off / other entity use this instead.
PLAYBOOK_SUBSIDIARY = ("Coverage", [
    "Record the leadership change at the subsidiary or spin-off in the coverage plan",
    "Check whether the unit is a separation or sale candidate (M&A read-across)"])

PLAYBOOK = {
    "csuite_departure": ("Coverage + Activism Defense", [
        "Request an introduction to the interim or incoming executive within two weeks",
        "Prepare a 100-day strategic portfolio review discussion for the incoming leadership",
        "Monitor for activist interest during the leadership transition"]),
    "retirement": ("Coverage", [
        "Update the coverage contact map with the planned succession",
        "Schedule a relationship meeting with the successor before the effective date"]),
    "appointment": ("Coverage", [
        "Pitch a 100-day strategic portfolio review to the incoming executive",
        "Update the coverage contact map and the board relationship plan"]),
    "board_departure": ("Coverage + Activism Defense", [
        "Check the 8-K for any stated disagreement with the board",
        "Update the board relationship plan; watch for activist nominations"]),
    "other_502": ("Coverage", [
        "Read the full Item 5.02 text to confirm what changed (often compensation terms)",
        "Note any change to executive incentives in the relationship file"]),
    "agreement": ("M&A Advisory + Leveraged Finance", [
        "Read the agreement summary and filed exhibit to classify it (M&A, financing or commercial)",
        "If M&A: prepare a competitor read-across M&A pitch for sector peers",
        "If financing: brief DCM / Leveraged Finance on refinancing and hedging needs"]),
    "acquisition": ("M&A Advisory", [
        "Prepare a competitor read-across M&A pitch for sector peers",
        "Offer a post-close integration and portfolio review discussion",
        "Check whether acquisition financing can be refinanced (DCM / Leveraged Finance)"]),
    "debt": ("DCM", [
        "Run a DCM refinancing review of the new obligation's terms and maturity",
        "Map the debt maturity profile from the latest 10-K debt note",
        "Open a rates / FX hedging discussion with the treasury team"]),
    "auditor_rotation": ("Coverage", [
        "Note the new audit firm in the relationship file",
        "Confirm the former auditor's letter (Exhibit 16) reports no disagreements"]),
    "auditor_dismissal": ("Coverage MD + Compliance (governance alert)", [
        "Escalate to the coverage MD and compliance before any new mandate",
        "Read the former auditor's letter (Exhibit 16) for any disagreements",
        "Confirm audited financials are reliable before capital-markets execution"]),
    "restatement": ("Coverage MD + Compliance (governance alert)", [
        "Escalate to the coverage MD and compliance before any new mandate",
        "Identify which periods are affected and pause use of them in any materials",
        "Confirm restated financials before capital-markets execution"]),
    "risk_surge": ("Coverage + Strategic Advisory", [
        "Review the new Item 1A paragraphs with the coverage team",
        "Prepare a strategic-vulnerability and defense-preparedness discussion for the next meeting",
        "Check whether sector peers added similar risk language (read-across)"]),
}

_ABBR = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Inc|Corp|Co|Ltd|No|Nos|St|Jr|Sr|vs|Jan|Feb|Mar|Apr|Jun|Jul|Aug|"
                   r"Sep|Sept|Oct|Nov|Dec|U\.S|U\.K|N\.A|L\.P|S\.A)|\b[A-Z])\.$")


def sentences(text):
    """Split flat text into sentences. Every sentence is an exact substring."""
    out, start = [], 0
    for m in re.finditer(r"[.!?][\"”’)]?\s+(?=[A-Z0-9(“\"])", text):
        end = m.start() + 1
        if _ABBR.search(text[max(0, end - 6):end]):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [s for s in out if len(s) > 25]


def item_sections(text, item):
    """Text after each 'Item X.XX' heading, up to the next item or signature."""
    out = []
    for m in re.finditer(r"\bItem\s*" + re.escape(item) + r"(?!\d)\.?", text, re.I):
        rest = text[m.end():]
        # stop at the next item *heading* (not a reference such as "set forth under Item 1.01")
        stop = None
        for n in re.finditer(r"\bItem\s*\d\.\d\d(?!\d)|\bSIGNATURES?\b", rest):
            before = rest[:n.start()].rstrip()
            if not before or before[-1] in ".;:☐)" or n.group(0).upper().startswith("SIGNATURE"):
                stop = n
                break
        body = rest[:stop.start()] if stop else rest[:6000]
        t = re.match(r"\s*[.:\-–—]?\s*" + TITLES[item] + r"\s*", body, re.I | re.S)
        out.append(body[t.end():] if t else body)
    return out


def is_title(sentence):
    """True if the sentence is (mostly) an official 8-K item title."""
    s = re.sub(r"^[\s;:.,\-–—]+", "", sentence)
    for pat in TITLES.values():
        m = re.match(pat, s, re.I | re.S)
        if m and len(s) - m.end() < 25:
            return True
    return False


BOILERPLATE = (r"\b(?:Commission File Number|check the appropriate box|forward-looking|"
               r"Securities Exchange Act of 1934|Exhibit 104|Cover Page Interactive|"
               r"incorporated (?:herein |into this Item \d\.\d\d )?by reference)\b")


def is_boilerplate(sentence):
    return is_title(sentence) or bool(re.search(BOILERPLATE, sentence, re.I))


# Scope of an executive title: "CEO of PT", "Chief Executive Officer of Honeywell
# Aerospace" or "CFO of its Aerospace segment" names another entity; a bare
# title, or one "of the Company" / of the registrant itself, is the parent's.
EXEC_TITLE = r"(?:(?i:chief (?:executive|financial|operating) officer)|CEO|CFO|COO)"
EXEC_OF = EXEC_TITLE + r"(?:\s+(?:of|at)\s+(?:(?i:the|our|its)\s+)?([A-Z][\w&.’'\-]*(?:\s+[A-Z][\w&.’'\-]*)*))?"
SCOPE_WORDS = r"^\s*(?:subsidiar\w*|spin[- ]?off|spun[- ]off|division|business unit|segment|business)\b"
BOARD_TARGET = (r"\b(?:as an? (?:independent |non-executive )?director|to (?:serve on|join) (?:the|its|our) Board|"
                r"to serve as an? (?:independent )?director|(?:retire|step down) from (?:the|its|our) Board)\b")
GENERIC = {"inc", "incorporated", "corp", "corporation", "co", "company", "the", "plc", "ltd", "holdings",
           "group", "international", "registrant", "and", "&", "board", "directors"}
STEP_DOWN = {8: 5, 5: 3}


def name_core(name):
    return {w for w in re.findall(r"[a-z0-9]+", name.lower().replace("’", "'")) if w not in GENERIC and w != "s"}


def exec_scope(sentence, company):
    """'parent_c_suite' or 'subsidiary_or_spinoff' for the executive titles in a sentence."""
    parent = name_core(company)
    scopes = []
    for m in re.finditer(EXEC_OF, sentence):
        ent, after = m.group(1), sentence[m.end():]
        if not ent:
            scopes.append("parent")  # bare title
        elif re.match(SCOPE_WORDS, after, re.I) or not name_core(ent) <= parent:
            scopes.append("other")   # another entity, or a segment/division/subsidiary of it
        else:
            scopes.append("parent")  # "of the Company" / the registrant's own name
    return "parent_c_suite" if "parent" in scopes or not scopes else "subsidiary_or_spinoff"


def score_502(sentence, company):
    """(subtype, score, rule, scope) for one Item 5.02 sentence, or None."""
    for sub, score, rule, test in RULES_502:
        if test(sentence):
            if sub == "board_departure" or (sub in ("appointment", "retirement") and
                                            (re.search(BOARD_TARGET, sentence, re.I) or not re.search(ROLE_EXEC, sentence))):
                return sub, score, rule, "board"
            scope = exec_scope(sentence, company)
            if scope == "subsidiary_or_spinoff":
                return sub, STEP_DOWN[score], rule + f"; title belongs to a subsidiary / spin-off / other entity ({score} -> {STEP_DOWN[score]})", scope
            return sub, score, rule, scope
    return None


def auditor_severe(sentence):
    """True if the sentence has dismissal / resignation / declined / a non-negated disagreement."""
    for m in re.finditer(AUDITOR_SEVERE, sentence, re.I):
        if m.group(1).lower().startswith("disagreement") and re.search(NEGATION, sentence[max(0, m.start() - 60):m.start()], re.I):
            continue
        return True
    return False


def scan_item(text, item, company):
    """Evidence sentence, subtype, score, rule, where it was found and scope."""
    secs = item_sections(text, item)
    where = f"Item {item} section"
    pools = [(s, where) for sec in secs for s in sentences(sec) if not is_boilerplate(s)]
    # "The information set forth under Item 1.01 above is incorporated ... by reference":
    # also read the referenced item's section.
    for sec in secs:
        ref = re.search(r"Item\s*(\d\.\d\d)(?!\d)[\s\S]{0,250}?incorporated", sec, re.I)
        if ref and ref.group(1) != item and ref.group(1) in TITLES:
            pools += [(s, f"Item {ref.group(1)} section (incorporated by reference into Item {item})")
                      for sec2 in item_sections(text, ref.group(1)) for s in sentences(sec2)
                      if not is_boilerplate(s)]
    if item == "5.02":
        best = None
        for s, w in pools:
            r = score_502(s, company)
            if r and (best is None or r[1] > best[2][1]):
                best = (s, w, r)
        if best:
            s, w, (sub, score, rule, scope) = best
            return s, w, sub, score, rule, scope
        if secs:
            first = next((s for s, _ in pools), None)
            sub, score, rule = OTHER_502
            return first, where, sub, score, rule, "n/a"
        return None, None, "leadership", None, "Item 5.02 text not found in the 8-K main document: not scored", "n/a"
    if item == "4.01":
        severe = [(s, w) for s, w in pools if auditor_severe(s)]
        if severe:
            return (severe[0][0], severe[0][1], "auditor_dismissal", AUDITOR_SEVERE_SCORE,
                    "dismissal / resignation / declined re-election / disagreement wording", "n/a")
        rule = "auditor change without dismissal, resignation or disagreement wording"
        for s, w in pools:
            if re.search(KEYWORDS[item], s, re.I):
                return s, w, "auditor_rotation", AUDITOR_ROUTINE_SCORE, rule, "n/a"
        if pools:
            return pools[0][0], pools[0][1] + " (first sentence)", "auditor_rotation", AUDITOR_ROUTINE_SCORE, rule, "n/a"
        return None, None, "auditor_rotation", AUDITOR_ROUTINE_SCORE, rule + " (text not found)", "n/a"
    kind, _, score = ITEMS[item]
    rule = f"Item {item} filed (fixed score {score})"
    for s, w in pools:
        if re.search(KEYWORDS[item], s, re.I):
            return s, w, kind, score, rule, "n/a"
    if pools:  # the item section exists: its first sentence is the evidence
        return pools[0][0], pools[0][1] + " (first sentence)", kind, score, rule, "n/a"
    # e.g. Item 2.03 "incorporated by reference" from Item 1.01: look in the whole document
    body = text.split("SIGNATURE")[0]
    for s in sentences(body):
        if is_boilerplate(s) or re.search(r"\b(?:Exchange Act|Securities Act)\b", s):
            continue  # cover-page boilerplate
        if re.search(KEYWORDS[item], s, re.I):
            return s, "document body (no matching sentence in the item section)", kind, score, rule, "n/a"
    return None, None, kind, score, rule, "n/a"


def build(ticker):
    man = load_manifest(ticker)
    docs = [d for d in man["documents"] if d["role"].startswith("recent_8k_")]
    signals, scanned = [], []
    for d in docs:
        items = [] if d.get("items") in (None, "", NOT_FOUND) else d["items"].split(",")
        scanned.append({"role": d["role"], "form": d["form"], "filing_date": d["filing_date"],
                        "accession": d["accession"], "items": d.get("items", NOT_FOUND), "url": d["url"]})
        hits = [i for i in items if i in ITEMS]
        if not hits:
            continue
        text = html_to_flat_text(read_cached_text(d["cache_file"])) if d.get("cache_file") else ""
        for item in hits:
            kind = ITEMS[item][0]
            s, where, sub, score, rule, scope = scan_item(text, item, man["company"]) if text else \
                (None, None, kind, ITEMS[item][2], "8-K main document not available", "n/a")
            snippet = s or NOT_FOUND
            group, actions = PLAYBOOK_SUBSIDIARY if scope == "subsidiary_or_spinoff" else \
                PLAYBOOK.get(sub, ("Coverage", ["Read the 8-K; no rule matched"]))
            signals.append({
                "source": "8-K", "item": item, "event_type": LABELS.get(sub, ITEMS[item][1]), "subtype": sub,
                "scope": scope, "score": score, "score_rule": rule,
                "form": d["form"], "filing_date": d["filing_date"], "accession": d["accession"],
                "items_listed": d["items"], "url": d["url"], "cache_file": d.get("cache_file", ""),
                "snippet": snippet, "snippet_location": where or NOT_FOUND,
                "playbook": {"group": group, "actions": actions}})

    # Item 1A new-risk surge, from brief.py's comparison of the two 10-Ks
    risk_path = os.path.join(out_dir(ticker), "risk_factor_changes.json")
    risk = json.load(open(risk_path)) if os.path.exists(risk_path) else None
    risk_note = "Item 1A comparison not available" if not risk else None
    if risk:
        new = [i for i in risk["items"] if i["change"] == "new" and i["score"] < RISK_SURGE_MAX_OVERLAP
               and word_count(i["latest"]) >= RISK_SURGE_MIN_WORDS]
        k10 = next((d for d in man["documents"] if d["role"] == "annual_latest"), {})
        if len(new) >= RISK_SURGE_MIN_NEW and k10.get("url") == risk["latest_10k"]:
            first = sentences(new[0]["latest"])
            snippet = first[0] if first else new[0]["latest"]
            group, actions = PLAYBOOK["risk_surge"]
            signals.append({
                "source": "10-K Item 1A", "item": "1A", "event_type": LABELS["risk_surge"],
                "subtype": "risk_surge", "scope": "n/a", "score": RISK_SURGE_SCORE,
                "score_rule": f"{RISK_SURGE_MIN_NEW}+ genuinely new Item 1A paragraphs (labelled new, word overlap "
                              f"< {RISK_SURGE_MAX_OVERLAP} with every prior paragraph, {RISK_SURGE_MIN_WORDS}+ words)",
                "new_paragraphs": len(new), "form": "10-K", "filing_date": k10.get("filing_date", NOT_FOUND),
                "accession": k10.get("accession", NOT_FOUND), "items_listed": "", "url": k10.get("url", NOT_FOUND),
                "cache_file": k10.get("cache_file", ""), "snippet": snippet,
                "snippet_location": "first genuinely new paragraph in Item 1A",
                "playbook": {"group": group, "actions": actions}})
        elif len(new) < RISK_SURGE_MIN_NEW:
            risk_note = (f"{len(new)} genuinely new Item 1A paragraphs, below the threshold of "
                         f"{RISK_SURGE_MIN_NEW}: no surge signal")

    for n, s in enumerate(signals, 1):
        s["id"] = f"C{n}"
    scores = [s["score"] for s in signals if s["score"] is not None]
    out = {
        "ticker": ticker, "company": man["company"],
        "composite_score": max(scores) if scores else 0,
        "composite_rule": "highest score among the signals below; 0 if there are none",
        "eightk_signal_count": sum(1 for s in signals if s["source"] == "8-K"),
        "scanned_8ks": scanned, "risk_surge_note": risk_note,
        "rules": {"items": {k: {"event_type": v[1], "score": v[2] if v[2] is not None else "per sentence"}
                            for k, v in ITEMS.items()},
                  "item_5_02": [{"subtype": r[0], "score": r[1], "rule": r[2]} for r in RULES_502]
                  + [{"subtype": OTHER_502[0], "score": OTHER_502[1], "rule": OTHER_502[2]}],
                  "item_4_01": {"severe": AUDITOR_SEVERE_SCORE, "routine": AUDITOR_ROUTINE_SCORE},
                  "item_5_02_scope": {"subsidiary_or_spinoff_step_down": {str(k): v for k, v in STEP_DOWN.items()}},
                  "risk_surge": {"min_new_paragraphs": RISK_SURGE_MIN_NEW, "max_overlap": RISK_SURGE_MAX_OVERLAP,
                                 "min_words": RISK_SURGE_MIN_WORDS, "score": RISK_SURGE_SCORE}},
        "disclaimer": "Rule-based triage scores and template coverage actions. Not a credit rating, "
                      "investment view or prediction. Read the cited filing before acting.",
        "signals": signals,
    }
    return out


def main(ticker):
    ticker = ticker.upper()
    out = build(ticker)
    path = os.path.join(out_dir(ticker), "catalysts.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"{ticker}: composite {out['composite_score']}/10, {len(out['signals'])} signals "
          f"({out['eightk_signal_count']} from 8-Ks); wrote {os.path.relpath(path)}")
    for s in out["signals"]:
        print(f"  {s['id']} {s['source']} {s['item']:<4} {str(s['score']):>4}  {s['subtype']:<17} "
              f"{s['snippet'][:90]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: python3 catalysts.py TICKER"))
