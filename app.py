"""EDGAR Research Platform: read-only dashboard over the pipeline's outputs.

Run:  streamlit run app.py

It only READS files under output/ (written by run_all.py). It makes no
network requests, sends nothing anywhere (telemetry is off in
.streamlit/config.toml), and adds no figures of its own: every number shown
comes from a row of financials.csv and carries that row's [R#] id.
"""
import csv
import difflib
import html
import json
import os
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from common import NOT_FOUND, display_value

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "output")

BG, CARD, BORDER, TEXT = "#0B1120", "#111827", "#1F2937", "#F9FAFB"
MUTED, ACCENT, POS, NEG, AMBER, SLATE = "#94A3B8", "#38BDF8", "#10B981", "#F43F5E", "#F59E0B", "#475569"

st.set_page_config(page_title="EDGAR Research Platform", page_icon="▣", layout="wide",
                   initial_sidebar_state="auto")

# ----------------------------------------------------------------- styling
st.markdown(f"""
<style>
  html, body, [data-testid="stAppViewContainer"] {{ background:{BG}; color:{TEXT};
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  [data-testid="stHeader"] {{ background: transparent; }}
  [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {{ display:none !important; }}
  .block-container {{ padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1500px; }}
  [data-testid="stSidebar"] {{ background:{CARD}; border-right:1px solid {BORDER}; }}
  h1, h2, h3, h4 {{ color:{TEXT}; letter-spacing:-0.01em; }}
  [data-testid="stMarkdownContainer"] h4 {{ font-size:1.05rem; font-weight:700; margin-top:.6rem; }}
  [data-testid="stMarkdownContainer"] h5 {{ font-size:0.95rem; font-weight:700; color:{ACCENT}; margin-top:1rem; }}
  .topbar {{ display:flex; justify-content:space-between; align-items:center; gap:1rem; flex-wrap:wrap;
      background:linear-gradient(90deg, {CARD} 0%, #0F172A 100%); border:1px solid {BORDER};
      border-radius:14px; padding:14px 20px; margin-bottom:14px; }}
  .topbar .title {{ font-size:1.25rem; font-weight:700; }}
  .topbar .title span {{ color:{ACCENT}; }}
  .topbar .sub {{ color:{MUTED}; font-size:0.82rem; margin-top:2px; }}
  .topbar .right {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; }}
  .chip {{ font-size:0.78rem; color:{MUTED}; border:1px solid {BORDER}; border-radius:999px; padding:4px 10px; }}
  .badge {{ font-size:0.78rem; font-weight:600; border-radius:999px; padding:5px 12px; white-space:nowrap; }}
  .badge.pass {{ color:{POS}; background:rgba(16,185,129,.12); border:1px solid rgba(16,185,129,.45); }}
  .badge.fail {{ color:{NEG}; background:rgba(244,63,94,.12); border:1px solid rgba(244,63,94,.45); }}
  .badge.none {{ color:{MUTED}; background:rgba(148,163,184,.10); border:1px solid {BORDER}; }}
  .co-head {{ display:flex; align-items:baseline; gap:12px; flex-wrap:wrap; margin:4px 0 2px; }}
  .co-head .tk {{ font-size:1.9rem; font-weight:800; }}
  .co-head .nm {{ font-size:1.05rem; color:{MUTED}; }}
  .note {{ color:{MUTED}; font-size:0.78rem; border-left:3px solid {BORDER}; padding:4px 10px; margin:6px 0 14px; }}
  .kpi {{ background:{CARD}; border:1px solid {BORDER}; border-radius:14px; padding:16px 18px; height:100%; }}
  .kpi .lbl {{ color:{MUTED}; font-size:0.78rem; text-transform:uppercase; letter-spacing:.06em; }}
  .kpi .val {{ font-size:1.65rem; font-weight:700; margin:6px 0 4px; font-variant-numeric: tabular-nums; }}
  .kpi .meta {{ color:{MUTED}; font-size:0.74rem; margin-top:8px; }}
  .yoy {{ display:inline-block; font-size:0.78rem; font-weight:600; border-radius:6px; padding:2px 8px; }}
  .yoy.pos {{ color:{POS}; background:rgba(16,185,129,.12); }}
  .yoy.neg {{ color:{NEG}; background:rgba(244,63,94,.12); }}
  .yoy.na {{ color:{MUTED}; background:rgba(148,163,184,.10); }}
  .card {{ background:{CARD}; border:1px solid {BORDER}; border-radius:12px; padding:14px 16px; margin-bottom:12px; }}
  .meta-card {{ background:{BG}; border:1px solid {BORDER}; border-radius:12px; padding:12px 14px; font-size:0.82rem; }}
  .meta-card .row {{ display:flex; justify-content:space-between; gap:8px; padding:3px 0; border-bottom:1px dashed {BORDER}; }}
  .meta-card .row:last-child {{ border-bottom:none; }}
  .meta-card .k {{ color:{MUTED}; }}
  .quote {{ background:{CARD}; border:1px solid {BORDER}; border-left:3px solid {ACCENT}; border-radius:10px;
      padding:12px 16px; margin-bottom:10px; font-size:0.95rem; line-height:1.55; }}
  .take {{ padding:8px 0; border-bottom:1px solid {BORDER}; line-height:1.55; }}
  details.cite {{ display:inline-block; position:relative; margin:0 2px; vertical-align:baseline; }}
  details.cite > summary {{ list-style:none; cursor:pointer; font-size:0.7rem; font-weight:700; color:{ACCENT};
      background:rgba(56,189,248,.10); border:1px solid rgba(56,189,248,.35); border-radius:6px; padding:0 6px; }}
  details.cite > summary::-webkit-details-marker {{ display:none; }}
  details.cite[open] > summary {{ background:rgba(56,189,248,.25); }}
  details.cite[open] {{ display:block; margin:4px 0 8px; }}
  details.cite > div {{ margin-top:6px; max-width:620px; background:#0F172A;
      border:1px solid {ACCENT}; border-radius:10px; padding:10px 12px; font-size:0.78rem; line-height:1.45;
      color:{TEXT}; box-shadow:0 12px 32px rgba(0,0,0,.55); }}
  details.cite code {{ white-space:pre-wrap; word-break:break-all; color:#CBD5E1; background:{BG}; font-size:0.72rem; }}
  .tag {{ display:inline-block; font-size:0.68rem; font-weight:800; letter-spacing:.06em; border-radius:5px; padding:2px 7px; margin-right:6px; }}
  .tag.new {{ color:#111827; background:{AMBER}; }}
  .tag.rew {{ color:#0B1120; background:{ACCENT}; }}
  .tag.res {{ color:{TEXT}; background:{SLATE}; }}
  .tag.rem {{ color:{TEXT}; background:{NEG}; }}
  .risk {{ background:{CARD}; border:1px solid {BORDER}; border-radius:12px; padding:14px 16px; margin-bottom:12px; line-height:1.55; font-size:0.9rem; }}
  .risk.new {{ border-left:4px solid {AMBER}; }}
  .risk.rem {{ border-left:4px solid {NEG}; }}
  .risk.rew {{ border-left:4px solid {ACCENT}; }}
  .risk .hd {{ color:{MUTED}; font-size:0.74rem; margin-bottom:6px; }}
  ins.add {{ text-decoration:none; color:{POS}; background:rgba(16,185,129,.14); border-radius:3px; }}
  del.cut {{ color:{NEG}; background:rgba(244,63,94,.12); border-radius:3px; }}
  .pill {{ display:inline-block; border:1px solid {BORDER}; border-radius:10px; padding:8px 14px; margin:0 8px 8px 0; background:{CARD}; }}
  .pill b {{ font-size:1.2rem; display:block; }}
  .pill span {{ color:{MUTED}; font-size:0.74rem; }}
  [data-baseweb="tab-list"] {{ gap:6px; border-bottom:1px solid {BORDER}; }}
  [data-baseweb="tab"] {{ background:transparent; border-radius:8px 8px 0 0; padding:8px 14px; }}
  [data-baseweb="tab"][aria-selected="true"] {{ color:{ACCENT}; }}
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------- helpers
def esc(s):
    """HTML-escape file content and neutralise '$' (Streamlit renders $..$ as LaTeX)."""
    return html.escape(str(s)).replace("$", "&#36;")


def md_safe(s):
    return str(s).replace("$", "\\$")


def sec_link(url, label=None):
    if isinstance(url, str) and re.match(r"^https://(www\.|data\.)?sec\.gov/", url):
        return f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{esc(label or url)}</a>'
    return esc(label or url or NOT_FOUND)


def mtime(path):
    return os.path.getmtime(path) if os.path.exists(path) else 0


@st.cache_data(show_spinner=False)
def _read(path, mt):  # mt (file mtime) is part of the cache key
    with open(path, encoding="utf-8") as f:
        return f.read()


def read(path):
    return _read(path, mtime(path)) if os.path.exists(path) else None


def read_json(path):
    t = read(path)
    return json.loads(t) if t else None


@st.cache_data(show_spinner=False)
def _rows(path, mt):  # mt (file mtime) is part of the cache key
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_rows(ticker):
    p = os.path.join(OUT, ticker, "financials.csv")
    return _rows(p, mtime(p)) if os.path.exists(p) else []


def read_tickers():
    out = []
    for line in (read(os.path.join(ROOT, "tickers.txt")) or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            t, _, sector = line.partition(",")
            out.append((t.strip().upper(), sector.strip() or "Other"))
    return out


def compact(value, units):
    if value in ("", None, NOT_FOUND):
        return NOT_FOUND
    v = float(value)
    sign = "-" if v < 0 else ""
    v = abs(v)
    if units == "USD":
        return f"{sign}${v / 1e9:,.2f}B" if v >= 1e9 else f"{sign}${v / 1e6:,.1f}M"
    if units == "USD billions":
        return f"{sign}${v:,.1f}B"
    if units == "USD/shares":
        return f"{sign}${v:,.2f}"
    if units == "shares":
        return f"{sign}{v / 1e9:,.2f}B shares"
    return f"{sign}{v:,}"


def sections(md):
    """brief.md / review.md -> {section title (lower): [lines]}"""
    out, cur = {}, "_top"
    for line in (md or "").splitlines():
        if line.startswith("## "):
            cur = line[3:].strip().lower()
            out[cur] = []
        else:
            out.setdefault(cur, []).append(line)
    return out


# ----------------------------------------------------------------- citations
def source_map(brief_md, manifest):
    """[S#] -> manifest document, parsed from the brief's Sources section."""
    by_url = {d["url"]: d for d in (manifest or {}).get("documents", [])}
    out = {}
    for line in sections(brief_md).get("sources", []):
        m = re.match(r"- \[(S\d+)\] .*?: (not found|https://\S+)", line)
        if m:
            out[m.group(1)] = by_url.get(m.group(2), {"description": NOT_FOUND, "url": NOT_FOUND})
    return out


def cite_html(cid, rows_by_id, smap):
    if cid.startswith("R"):
        r = rows_by_id.get(cid)
        if not r:
            body = f"{esc(cid)}: not in financials.csv"
        else:
            val = display_value(r["value"], r["units"]) if r["value"] != NOT_FOUND else NOT_FOUND
            parts = [f"<b>{esc(cid)} · {esc(r['metric'])}</b>",
                     f"Value: <b>{esc(val)}</b> <span style='color:{MUTED}'>(exact: {esc(r['value'])} {esc(r['units'])})</span>",
                     f"Period: {esc(r['period_type'])} {esc(r['period_start'])} → {esc(r['period_end'])}",
                     f"Form {esc(r['form'])} · filed {esc(r['filing_date'])} · accession {esc(r['accession'])}",
                     f"Evidence: {esc(r['evidence_type'])}" + (f" · tag <code>{esc(r['xbrl_tag'])}</code>" if r['xbrl_tag'] else ""),
                     ]
            if r["formula"]:
                parts.append(f"Formula: <code>{esc(r['formula'])}</code> ({esc(r['note'])})")
            if r["source_url"]:
                parts.append("Source: " + sec_link(r["source_url"]))
            if r["snippet"]:
                sn = r["snippet"] if len(r["snippet"]) < 600 else r["snippet"][:600] + " …"
                parts.append(f"Snippet (verbatim):<br><code>{esc(sn)}</code>")
            body = "<br>".join(parts)
    else:
        d = smap.get(cid)
        if not d:
            body = f"{esc(cid)}: not in Sources"
        else:
            parts = [f"<b>{esc(cid)} · {esc(d.get('description', ''))}</b>"]
            if d.get("form"):
                parts.append(f"Form {esc(d['form'])} · filed {esc(d.get('filing_date', ''))} · "
                             f"period {esc(d.get('report_date', ''))}")
            if d.get("accession"):
                parts.append(f"Accession {esc(d['accession'])}")
            parts.append("URL: " + sec_link(d.get("url")))
            if d.get("reason"):
                parts.append(f"Reason: {esc(d['reason'])}")
            body = "<br>".join(parts)
    return f'<details class="cite"><summary>{esc(cid)}</summary><div>{body}</div></details>'


def with_cites(text, rows_by_id, smap):
    """Escape a line of brief text and turn [R#]/[S#] into expandable badges."""
    out, pos = [], 0
    for m in re.finditer(r"\[([RS]\d+)\]", text):
        out.append(esc(text[pos:m.start()]))
        out.append(cite_html(m.group(1), rows_by_id, smap))
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


# ----------------------------------------------------------------- data
tickers = read_tickers()
status = read_json(os.path.join(OUT, "status.json")) or {"companies": {}}
companies = status.get("companies", {})


def company_name(t):
    c = companies.get(t, {}).get("company")
    if not c:
        man = read_json(os.path.join(OUT, t, "manifest.json"))
        c = man["company"] if man else ""
    return c


# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"<div style='font-weight:800;font-size:1.05rem;margin-bottom:2px'>EDGAR <span style='color:{ACCENT}'>Research</span></div>"
                f"<div style='color:{MUTED};font-size:0.78rem;margin-bottom:12px'>{len(tickers)} US large caps · SEC filings only</div>",
                unsafe_allow_html=True)
    sectors = sorted({s for _, s in tickers})
    sector = st.selectbox("Sector", ["All sectors"] + sectors)
    options = [t for t, s in tickers if sector == "All sectors" or s == sector]
    default = options.index("AAPL") if "AAPL" in options else 0
    ticker = st.selectbox("Company (type to search)", options, index=default,
                          format_func=lambda t: f"{t} · {company_name(t) or 'not yet generated'}")

tdir = os.path.join(OUT, ticker)
manifest = read_json(os.path.join(tdir, "manifest.json"))
rows = read_rows(ticker)
rows_by_id = {r["row_id"]: r for r in rows}
brief_md = read(os.path.join(tdir, "brief.md"))
review_md = read(os.path.join(tdir, "review.md"))
check_md = read(os.path.join(tdir, "check_report.md"))
risk = read_json(os.path.join(tdir, "risk_factor_changes.json"))
entry = companies.get(ticker, {})
docs = {d["role"]: d for d in (manifest or {}).get("documents", [])}
smap = source_map(brief_md, manifest)

m = re.search(r"Result: (PASS|FAIL)", check_md or "")
check_result = m.group(1) if m else None

with st.sidebar:
    def mrow(k, v):
        return f"<div class='row'><span class='k'>{esc(k)}</span><span>{esc(v)}</span></div>"
    k10, q10, er = docs.get("annual_latest", {}), docs.get("quarterly_latest", {}), docs.get("earnings_release", {})
    st.markdown("<div class='meta-card'>"
                + mrow("CIK", (manifest or {}).get("cik", NOT_FOUND))
                + mrow("Latest 10-K filed", k10.get("filing_date", NOT_FOUND))
                + mrow("10-K period end", k10.get("report_date", NOT_FOUND))
                + mrow("Latest 10-Q filed", q10.get("filing_date", NOT_FOUND))
                + mrow("10-Q period end", q10.get("report_date", NOT_FOUND))
                + mrow("Earnings release", er.get("filing_date", NOT_FOUND))
                + mrow("Last checked (UTC)", (entry.get("last_checked_utc") or NOT_FOUND)[:16].replace("T", " "))
                + mrow("Last changed (UTC)", (entry.get("last_changed_utc") or NOT_FOUND)[:16].replace("T", " "))
                + "</div>", unsafe_allow_html=True)
    st.write("")
    if rows:
        st.download_button("⬇ financials.csv", data=read(os.path.join(tdir, "financials.csv")),
                           file_name=f"{ticker}_financials.csv", mime="text/csv", width="stretch")
    if brief_md:
        st.download_button("⬇ brief.md", data=brief_md, file_name=f"{ticker}_brief.md",
                           mime="text/markdown", width="stretch")
    if review_md:
        st.download_button("⬇ review.md", data=review_md, file_name=f"{ticker}_review.md",
                           mime="text/markdown", width="stretch")
    n_pass = sum(1 for t, _ in tickers if companies.get(t, {}).get("check") == "PASS")
    st.markdown(f"<div style='color:{MUTED};font-size:0.74rem;margin-top:14px'>Coverage: {n_pass}/{len(tickers)} "
                "companies pass check.py.<br>Data: SEC EDGAR only. No investment recommendation. "
                "Not reviewed by a human until the checklist is worked through.</div>", unsafe_allow_html=True)

# ----------------------------------------------------------------- header
sync = (status.get("last_sync_utc") or "never")[:16].replace("T", " ")
if check_result == "PASS":
    badge = "<span class='badge pass'>● Source-traced · check.py PASS</span>"
elif check_result == "FAIL":
    badge = "<span class='badge fail'>● check.py FAIL — see checklist tab</span>"
else:
    badge = "<span class='badge none'>● Not yet generated</span>"
st.markdown(f"""
<div class="topbar">
  <div><div class="title">EDGAR <span>Research Platform</span></div>
       <div class="sub">Public-company briefs built only from SEC filings · every figure traceable to its source</div></div>
  <div class="right"><span class="chip">Last daily sync: {esc(sync)} UTC</span>{badge}</div>
</div>""", unsafe_allow_html=True)

if not manifest or not rows:
    st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span></div>", unsafe_allow_html=True)
    st.info(f"No output for {ticker} yet. It is generated by the daily run "
            f"(`python3 run_all.py --all`)." + (f" Last error: {entry['error']}" if entry.get("error") else ""))
    st.stop()

st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span><span class='nm'>{esc(manifest['company'])}</span>"
            f"<span class='chip'>{esc(entry.get('sector', ''))}</span></div>", unsafe_allow_html=True)
st.markdown("<div class='note'>Automated summary of SEC filings. 10-Q and earnings-release figures are unaudited; "
            "10-K figures are as filed. Nothing here is an investment recommendation or has been reviewed by a person. "
            "Click any <b>R#</b> / <b>S#</b> badge to see the exact source and snippet.</div>", unsafe_allow_html=True)


# ----------------------------------------------------------------- KPI cards
def find(role, metric, ptype=None):
    for r in rows:
        if r["source_role"] == role and r["metric"] == metric and (ptype is None or r["period_type"] == ptype):
            return r
    return None


def change_row(new, old):
    if not new or not old:
        return None
    for r in rows:
        if r["formula"] == f"pct_change({new['row_id']},{old['row_id']})":
            return r
    return None


KPIS = [("Revenue", "Latest quarter revenue"), ("Operating income", "Operating income"),
        ("Net income", "Net income"), ("Diluted EPS", "Diluted EPS")]
cols = st.columns(4)
for col, (metric, label) in zip(cols, KPIS):
    new = find("quarterly_latest", metric, "quarter")
    old = find("quarterly_prior_year", metric, "quarter")
    ch = change_row(new, old)
    if new and new["value"] != NOT_FOUND:
        val = compact(new["value"], new["units"])
        meta = f"Quarter ended {new['period_end']} · 10-Q"
        cid = new["row_id"]
    else:
        val, meta, cid = NOT_FOUND, "No quarterly XBRL fact for this filing", new["row_id"] if new else ""
    if ch:
        pct = float(ch["value"])
        yoy = f"<span class='yoy {'pos' if pct >= 0 else 'neg'}'>{'▲' if pct >= 0 else '▼'} {pct:+.1f}% YoY</span>"
        cids = f"{cid} {ch['row_id']}"
    else:
        yoy, cids = "<span class='yoy na'>YoY not found</span>", cid
    badges = " ".join(cite_html(c, rows_by_id, smap) for c in cids.split() if c)
    col.markdown(f"<div class='kpi'><div class='lbl'>{esc(label)}</div><div class='val'>{esc(val)}</div>"
                 f"{yoy}<div class='meta'>{esc(meta)} {badges}</div></div>", unsafe_allow_html=True)

st.write("")


# ----------------------------------------------------------------- charts
def plot_layout(fig, title):
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color=TEXT), x=0.01),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=MUTED, family="Inter, -apple-system, Segoe UI, sans-serif", size=12),
        barmode="group", bargap=0.28, bargroupgap=0.08, height=370,
        margin=dict(l=10, r=10, t=44, b=40),
        legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="center", x=0.5, bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(gridcolor=BORDER, zerolinecolor=BORDER, tickprefix="$", ticksuffix="B", tickformat=",.0f"),
        xaxis=dict(gridcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#0F172A", bordercolor=ACCENT, font=dict(color=TEXT)))
    return fig


def bars(pairs, new_role, old_role, ptype):
    """pairs: [(metric, label)] -> x labels, latest/prior values in $B, hover text."""
    x, a, b, ha, hb = [], [], [], [], []
    for metric, lbl in pairs:
        n, o = find(new_role, metric, ptype), find(old_role, metric, ptype)
        if not n or n["value"] == NOT_FOUND:
            continue
        x.append(lbl)
        a.append(float(n["value"]) / 1e9)
        ha.append(f"{n['row_id']} · {display_value(n['value'], n['units'])} · {n['period_end']}")
        if o and o["value"] != NOT_FOUND:
            b.append(float(o["value"]) / 1e9)
            hb.append(f"{o['row_id']} · {display_value(o['value'], o['units'])} · {o['period_end']}")
        else:
            b.append(None)
            hb.append("not found")
    return x, a, b, ha, hb


c1, c2 = st.columns([1.15, 1])
with c1:
    x, a, b, ha, hb = bars([("Revenue", "Revenue"), ("Operating income", "Operating income"),
                            ("Net income", "Net income")], "quarterly_latest", "quarterly_prior_year", "quarter")
    if x:
        fig = go.Figure()
        fig.add_bar(name="Prior-year quarter", x=x, y=b, marker_color=SLATE, hovertext=hb,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        fig.add_bar(name="Latest quarter", x=x, y=a, marker_color=ACCENT, hovertext=ha,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        st.plotly_chart(plot_layout(fig, "Latest quarter vs prior-year quarter (10-Q, $B)"),
                        width="stretch", config={"displayModeBar": False})
    else:
        st.markdown("<div class='card'>Quarterly comparison: not found in XBRL facts.</div>", unsafe_allow_html=True)
with c2:
    # Use whichever filing has the most recent balance-sheet date.
    bs_new = max(("quarterly_latest", "annual_latest"),
                 key=lambda r: (find(r, "Total assets", "instant") or {}).get("period_end", ""))
    bs_old = "quarterly_prior_year" if bs_new == "quarterly_latest" else "annual_prior"
    x, a, b, ha, hb = bars([("Cash and cash equivalents", "Cash & equivalents"), ("Total assets", "Total assets"),
                            ("Total liabilities", "Total liabilities")], bs_new, bs_old, "instant")
    if x:
        asof = (find(bs_new, "Total assets", "instant") or {}).get("period_end", "")
        fig = go.Figure()
        fig.add_bar(name="One year earlier", x=x, y=b, marker_color=SLATE, hovertext=hb,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        fig.add_bar(name=f"As of {asof}", x=x, y=a, marker_color=POS, hovertext=ha,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        st.plotly_chart(plot_layout(fig, f"Balance sheet snapshot ({'10-Q' if bs_new.startswith('q') else '10-K'}, $B)"),
                        width="stretch", config={"displayModeBar": False})
    else:
        st.markdown("<div class='card'>Balance sheet: not found in XBRL facts.</div>", unsafe_allow_html=True)

# ----------------------------------------------------------------- tabs
t1, t2, t3, t4 = st.tabs(["Executive Brief", "Financials & Audit Trail", "Item 1A Risk Diffs",
                          "Analyst Review Checklist"])
B = sections(brief_md)

with t1:
    left, right = st.columns([1.25, 1])
    with left:
        st.markdown("#### Business summary · 10-K Item 1 (verbatim)")
        quotes = [l for l in B.get("business summary", []) if l.startswith("> ")]
        if not quotes:
            st.markdown(f"<div class='card'>{with_cites(' '.join(B.get('business summary', [])), rows_by_id, smap)}</div>",
                        unsafe_allow_html=True)
        for q in quotes:
            st.markdown(f"<div class='quote'>{with_cites(q[2:], rows_by_id, smap)}</div>", unsafe_allow_html=True)
    with right:
        st.markdown("#### Key takeaways (from financials.csv)")
        takes = []
        for metric, role, ptype, what in (("Revenue", "quarterly_latest", "quarter", "Quarterly revenue"),
                                          ("Net income", "quarterly_latest", "quarter", "Quarterly net income"),
                                          ("Diluted EPS", "quarterly_latest", "quarter", "Quarterly diluted EPS"),
                                          ("Revenue", "annual_latest", "fiscal year", "Fiscal-year revenue"),
                                          ("Net income", "annual_latest", "fiscal year", "Fiscal-year net income"),
                                          ("Operating cash flow", "annual_latest", "fiscal year", "Fiscal-year operating cash flow")):
            n = find(role, metric, ptype)
            if not n or n["value"] == NOT_FOUND:
                continue
            o = find("quarterly_prior_year" if role.startswith("q") else "annual_prior", metric, ptype)
            ch = change_row(n, o)
            s = f"{what} of {display_value(n['value'], n['units'])} for the period ending {n['period_end']} [{n['row_id']}]"
            if ch:
                s += f", {display_value(ch['value'], 'percent')} versus a year earlier [{ch['row_id']}]"
            takes.append(s + ".")
        for l in B.get("what changed", []):
            if l.startswith("- Release headline revenue"):
                takes.append(l[2:])
        k_sid = next((k for k, v in smap.items() if v.get("url") == (risk or {}).get("latest_10k")), "")
        if risk and k_sid:
            cnt = {k: sum(1 for i in risk["items"] if i["change"] == k) for k in ("new", "reworded", "removed")}
            takes.append(f"Item 1A risk factors: {cnt['new']} new, {cnt['reworded']} reworded and {cnt['removed']} "
                         f"removed paragraphs versus the prior 10-K (word-overlap heuristic) "
                         f"[{k_sid}].")
        if not takes:
            takes = [f"Key figures: {NOT_FOUND}."]
        st.markdown("".join(f"<div class='take'>{with_cites(t, rows_by_id, smap)}</div>" for t in takes),
                    unsafe_allow_html=True)
        st.markdown("#### Open due-diligence questions")
        qs = [l[2:] for l in B.get("open questions", []) if l.startswith("- ")]
        st.markdown("".join(f"<div class='take'>◦ {with_cites(q, rows_by_id, smap)}</div>" for q in qs) or "None.",
                    unsafe_allow_html=True)
    with st.expander("Full brief.md (as generated, with source list)"):
        st.markdown(md_safe(brief_md))

with t2:
    df = pd.DataFrame(rows)
    df.insert(4, "display", [display_value(v, u) if v != NOT_FOUND else NOT_FOUND
                             for v, u in zip(df["value"], df["units"])])
    f1, f2, f3 = st.columns([2, 1.3, 1.3])
    q = f1.text_input("Search metric, tag, snippet, accession…", "")
    roles = f2.multiselect("Source document", sorted(df["source_role"].unique()))
    evs = f3.multiselect("Evidence type", sorted(df["evidence_type"].unique()))
    view = df
    if q:
        mask = view.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)
        view = view[mask]
    if roles:
        view = view[view["source_role"].isin(roles)]
    if evs:
        view = view[view["evidence_type"].isin(evs)]
    st.caption(f"{len(view)} of {len(df)} rows · value = exact figure as filed; display = rounded rendering used in the brief")
    st.dataframe(
        view[["row_id", "metric", "display", "value", "units", "period_type", "period_start", "period_end", "form",
              "filing_date", "accession", "evidence_type", "xbrl_tag", "snippet", "formula", "source_url"]],
        hide_index=True, width="stretch", height=460,
        column_config={
            "row_id": st.column_config.TextColumn("Row", width="small"),
            "display": st.column_config.TextColumn("Display"),
            "value": st.column_config.TextColumn("Exact value"),
            "snippet": st.column_config.TextColumn("Inline filing snippet", width="large"),
            "source_url": st.column_config.LinkColumn("Source", display_text="open filing ↗"),
        })
    st.markdown("##### Inspect one row")
    pick = st.selectbox("Row", list(view["row_id"]) or ["—"],
                        format_func=lambda i: f"{i} · {rows_by_id[i]['metric']} · {rows_by_id[i]['source_role']}"
                        if i in rows_by_id else i)
    if pick in rows_by_id:
        r = rows_by_id[pick]
        a_, b_ = st.columns([1, 1.4])
        a_.markdown(
            "<div class='card'>"
            f"<b>{esc(r['metric'])}</b><br>"
            f"<span style='font-size:1.4rem;font-weight:700'>{esc(display_value(r['value'], r['units']) if r['value'] != NOT_FOUND else NOT_FOUND)}</span><br>"
            f"<span style='color:{MUTED}'>exact {esc(r['value'])} {esc(r['units'])}</span><br><br>"
            f"Period: {esc(r['period_type'])} {esc(r['period_start'])} → {esc(r['period_end'])}<br>"
            f"Form {esc(r['form'])} · filed {esc(r['filing_date'])}<br>Accession {esc(r['accession'])}<br>"
            f"Evidence: {esc(r['evidence_type'])}<br>"
            + (f"XBRL tag: <code>{esc(r['xbrl_tag'])}</code><br>" if r["xbrl_tag"] else "")
            + (f"Formula: <code>{esc(r['formula'])}</code><br>" if r["formula"] else "")
            + (f"Note: {esc(r['note'])}<br>" if r["note"] else "")
            + (f"Source: {sec_link(r['source_url'])}" if r["source_url"] else "")
            + "</div>", unsafe_allow_html=True)
        with b_:
            st.caption("Verbatim snippet from the cached source file (check.py confirms it is present)")
            st.code(r["snippet"] or "(no snippet: " + (r["note"] or r["evidence_type"]) + ")", language="html",
                    wrap_lines=True)

with t3:
    if not risk:
        st.info("Risk-factor comparison not available: Item 1A could not be located in both the latest and "
                "the prior 10-K (see review.md).")
    else:
        items = risk["items"]
        cnt = {k: sum(1 for i in items if i["change"] == k) for k in ("new", "reworded", "restructured", "removed")}
        st.markdown(
            f"<span class='pill'><b style='color:{AMBER}'>{cnt['new']}</b><span>New</span></span>"
            f"<span class='pill'><b style='color:{ACCENT}'>{cnt['reworded']}</b><span>Reworded</span></span>"
            f"<span class='pill'><b>{cnt['restructured']}</b><span>Split / merged</span></span>"
            f"<span class='pill'><b style='color:{NEG}'>{cnt['removed']}</b><span>Removed</span></span>"
            f"<span class='pill'><b style='color:{MUTED}'>{risk['unchanged']}</b><span>Unchanged</span></span>",
            unsafe_allow_html=True)
        st.caption("Item 1A paragraphs of the latest vs prior 10-K, matched by word overlap. A heuristic: "
                   "read both filings before relying on a 'new' label. Latest: "
                   + risk["latest_10k"] + " · Prior: " + risk["prior_10k"])
        g1, g2, g3 = st.columns([1.4, 2, 1])
        kinds = g1.multiselect("Show", ["new", "reworded", "restructured", "removed"], default=["new", "reworded"],
                               format_func=lambda k: {"new": "New", "reworded": "Reworded",
                                                      "restructured": "Split / merged", "removed": "Removed"}[k])
        kw = g2.text_input("Keyword filter (e.g. artificial intelligence, tariff, China)", "")
        limit = g3.number_input("Max cards", 5, 200, 25, step=5)
        sel = [i for i in items if i["change"] in kinds
               and (not kw or kw.lower() in (i["latest"] + " " + i["prior"]).lower())]
        if kw:
            pat = re.compile(re.escape(esc(kw)), re.I)
            mark = lambda s: pat.sub(lambda m_: f"<mark>{m_.group(0)}</mark>", s)
        else:
            mark = lambda s: s
        st.caption(f"{len(sel)} matching paragraphs")
        for i in sel[: int(limit)]:
            if i["change"] == "reworded":
                a_w, b_w = i["prior"].split(), i["latest"].split()
                sm = difflib.SequenceMatcher(a=a_w, b=b_w, autojunk=False)
                old_h, new_h = [], []
                for op, i1, i2, j1, j2 in sm.get_opcodes():
                    o, n = esc(" ".join(a_w[i1:i2])), esc(" ".join(b_w[j1:j2]))
                    if op == "equal":
                        old_h.append(o); new_h.append(n)
                    else:
                        if o: old_h.append(f"<del class='cut'>{o}</del>")
                        if n: new_h.append(f"<ins class='add'>{n}</ins>")
                L_, R_ = st.columns(2)
                L_.markdown(f"<div class='risk'><div class='hd'><span class='tag res'>PRIOR 10-K</span>"
                            f"{esc(i['prior_source'])} · overlap {i['score']:.2f}</div>{mark(' '.join(old_h))}</div>",
                            unsafe_allow_html=True)
                R_.markdown(f"<div class='risk rew'><div class='hd'><span class='tag rew'>REWORDED</span>"
                            f"latest 10-K {esc(i['latest_source'])}</div>{mark(' '.join(new_h))}</div>",
                            unsafe_allow_html=True)
            elif i["change"] == "new":
                st.markdown(f"<div class='risk new'><div class='hd'><span class='tag new'>NEW</span>latest 10-K "
                            f"{esc(i['latest_source'])} · best overlap with any prior paragraph {i['score']:.2f}</div>"
                            f"{mark(esc(i['latest']))}</div>", unsafe_allow_html=True)
            elif i["change"] == "removed":
                st.markdown(f"<div class='risk rem'><div class='hd'><span class='tag rem'>REMOVED</span>prior 10-K "
                            f"{esc(i['prior_source'])} · no close match in latest</div>{mark(esc(i['prior']))}</div>",
                            unsafe_allow_html=True)
            else:
                st.markdown(f"<div class='risk'><div class='hd'><span class='tag res'>SPLIT / MERGED</span>latest 10-K "
                            f"{esc(i['latest_source'])} · containment {i['score']:.2f}</div>{mark(esc(i['latest']))}</div>",
                            unsafe_allow_html=True)

with t4:
    st.markdown("#### Automated verification (check.py)")
    if check_md:
        fails = re.findall(r"^- (\[.*)$", check_md.split("## Warnings")[0], re.M)
        warns = [w for w in re.findall(r"^- (.*)$", check_md.split("## Warnings")[-1], re.M) if w != "none"]
        cls = "pass" if check_result == "PASS" else "fail"
        st.markdown(f"<div class='card'><span class='badge {cls}'>check.py {esc(check_result)}</span> "
                    f"<span style='color:{MUTED};margin-left:8px'>{len(fails)} failures · {len(warns)} warnings · "
                    f"{len(rows)} CSV rows</span><br><br>"
                    + ("".join(f"<div style='color:{NEG}'>✕ {esc(f)}</div>" for f in fails))
                    + ("".join(f"<div style='color:{AMBER}'>! {esc(w)}</div>" for w in warns))
                    + ("" if fails or warns else f"<div style='color:{POS}'>✓ Every number, date, quote and snippet traced to "
                       "its source; no investment-view wording.</div>")
                    + "</div>", unsafe_allow_html=True)
    st.markdown("#### Analyst due-diligence checklist")
    st.caption("Ticks are kept only in this browser session; they are not saved or sent anywhere.")
    boxes = [l for l in (review_md or "").splitlines() if l.startswith("- [ ] ")]
    done = sum(1 for i in range(len(boxes)) if st.session_state.get(f"chk-{ticker}-{i}"))
    st.progress(done / len(boxes) if boxes else 0.0, text=f"{done} of {len(boxes)} verification steps done")
    i_box, buf = 0, []

    def flush():
        if buf:
            st.markdown(md_safe("\n".join(re.sub(r"^## ", "##### ", x) for x in buf)))
            buf.clear()

    for line in (review_md or "").splitlines()[1:]:
        if line.startswith("- [ ] "):
            flush()
            st.checkbox(md_safe(line[6:]), key=f"chk-{ticker}-{i_box}")
            i_box += 1
        else:
            buf.append(line)
    flush()
