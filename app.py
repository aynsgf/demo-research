"""LUMEN: SEC EDGAR Intelligence. Read-only dashboard over the pipeline's outputs.

Run:  streamlit run app.py

It only READS files under output/ (written by run_all.py). It makes no
network requests and sends nothing anywhere: telemetry is off in
.streamlit/config.toml and the fonts are self-hosted in static/fonts
(SIL Open Font License), so the browser never contacts a font CDN.
It adds no figures of its own: every number shown comes from a row of
financials.csv and carries that row's [R#] id.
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

# Terminal palette: black canvas, amber data, green/red changes, monospace throughout.
BG, PANEL, BORDER, TEXT = "#000000", "#0A0A0A", "#262626", "#E5E5E5"
MUTED, ACCENT, POS, NEG = "#8A8A8A", "#FFB000", "#00D26A", "#FF4D4D"
LINK, LINK_DIM, NEWC, PRIOR = "#4FC3F7", "#1E4A5C", "#4FC3F7", "#5C5C5C"
CARD, AMBER, SLATE, GRID = PANEL, NEWC, PRIOR, "#1C1C1C"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
FONT_DIR = "app/static/fonts"  # served by Streamlit static serving (see config.toml)

st.set_page_config(page_title="LUMEN — SEC EDGAR Terminal", page_icon="▮", layout="wide",
                   initial_sidebar_state="auto")


def _font_faces():
    return "\n".join(
        f"@font-face {{ font-family:'JetBrains Mono'; font-style:normal; font-weight:{w}; font-display:swap; "
        f"src:url('{FONT_DIR}/jetbrains-mono-latin-{w}-normal.woff2') format('woff2'); }}"
        for w in (400, 500, 600))



st.markdown("<style>" + _font_faces() + f"""
  html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"] {{
      background:{BG}; color:{TEXT}; font-family:{MONO}; }}
  [data-testid="stHeader"] {{ background:transparent; }}
  [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {{ display:none !important; }}
  .block-container {{ padding-top:1rem; padding-bottom:3rem; max-width:1560px; }}
  p, li, label, span, div, input, textarea, button {{ font-family:{MONO}; }}
  h1, h2, h3, h4, h5 {{ font-family:{MONO} !important; color:{ACCENT}; letter-spacing:.06em; text-transform:uppercase; }}
  h1 *, h2 *, h3 *, h4 *, h5 * {{ font-family:inherit !important; }}
  [data-testid="stMarkdownContainer"] h4 {{ font-size:.8rem; font-weight:600; margin:.6rem 0 .5rem;
      padding-bottom:6px; border-bottom:1px solid {BORDER}; }}
  [data-testid="stMarkdownContainer"] h5 {{ font-size:.74rem; font-weight:600; margin-top:1rem; }}
  [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {{ font-size:.84rem; }}
  code, pre {{ font-family:{MONO} !important; }}
  a {{ color:{LINK}; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .mono {{ font-variant-numeric:tabular-nums; }}

  /* ---------- top status bar ---------- */
  .bar {{ display:flex; align-items:stretch; flex-wrap:wrap; border:1px solid {BORDER}; border-top:2px solid {ACCENT};
      background:{PANEL}; margin:0 0 14px; font-size:.76rem; }}
  .bar > div {{ padding:8px 14px; border-right:1px solid {BORDER}; display:flex; align-items:center; gap:8px;
      white-space:nowrap; }}
  .bar .brand {{ color:#000; background:{ACCENT}; font-weight:600; letter-spacing:.3em; }}
  .bar .k {{ color:{MUTED}; text-transform:uppercase; letter-spacing:.08em; }}
  .bar .v {{ color:{TEXT}; }}
  .bar .grow {{ flex:1; border-right:none; }}
  .bar .stat {{ border-right:none; border-left:1px solid {BORDER}; }}
  .st-pass {{ color:{POS}; font-weight:600; }} .st-fail {{ color:{NEG}; font-weight:600; }} .st-none {{ color:{MUTED}; }}

  /* ---------- company header ---------- */
  .co-head {{ display:flex; align-items:baseline; gap:14px; flex-wrap:wrap; margin:2px 0 2px; }}
  .co-head .tk {{ font-size:2rem; font-weight:600; color:{ACCENT}; letter-spacing:.02em; }}
  .co-head .nm {{ font-size:1.05rem; color:{TEXT}; text-transform:uppercase; letter-spacing:.04em; }}
  .chip {{ font-size:.7rem; color:{MUTED}; border:1px solid {BORDER}; padding:2px 8px; text-transform:uppercase; }}
  .note {{ color:{MUTED}; font-size:.72rem; margin:4px 0 14px; }}

  /* ---------- KPI panels ---------- */
  .kpi {{ background:{PANEL}; border:1px solid {BORDER}; padding:12px 14px; height:100%; }}
  .kpi .lbl {{ color:{MUTED}; font-size:.66rem; text-transform:uppercase; letter-spacing:.14em; }}
  .kpi .val {{ font-variant-numeric:tabular-nums; font-size:1.7rem; font-weight:600; color:{ACCENT}; margin:6px 0 4px; }}
  .kpi .meta {{ color:{MUTED}; font-size:.68rem; margin-top:8px; }}
  .yoy {{ font-variant-numeric:tabular-nums; font-size:.8rem; font-weight:600; }}
  .yoy.pos {{ color:{POS}; }} .yoy.neg {{ color:{NEG}; }} .yoy.na {{ color:{MUTED}; }}

  /* ---------- panels, quotes, takeaways ---------- */
  .card {{ background:{PANEL}; border:1px solid {BORDER}; padding:12px 14px; margin-bottom:10px; font-size:.82rem; }}
  .meta-card {{ border:1px solid {BORDER}; background:{PANEL}; padding:6px 10px; font-size:.72rem; }}
  .meta-card .row {{ display:flex; justify-content:space-between; gap:8px; padding:5px 0; border-bottom:1px dashed {BORDER}; }}
  .meta-card .row:last-child {{ border-bottom:none; }}
  .meta-card .k {{ color:{MUTED}; text-transform:uppercase; font-size:.64rem; letter-spacing:.06em; }}
  .meta-card .v {{ font-variant-numeric:tabular-nums; color:{ACCENT}; }}
  .quote {{ border-left:2px solid {ACCENT}; background:{PANEL}; padding:10px 14px; margin-bottom:10px;
      font-size:.84rem; line-height:1.6; color:{TEXT}; }}
  .take {{ padding:8px 0; border-bottom:1px dashed {BORDER}; line-height:1.6; font-size:.82rem; }}

  /* ---------- citation tags ---------- */
  details.cite {{ display:inline-block; margin:0 2px; vertical-align:baseline; }}
  details.cite[open] {{ display:block; margin:6px 0 10px; }}
  details.cite > summary {{ list-style:none; cursor:pointer; display:inline-block; font-size:.66rem; font-weight:600;
      color:{LINK}; border:1px solid {LINK_DIM}; padding:0 5px; }}
  details.cite > summary::before {{ content:"["; }} details.cite > summary::after {{ content:"]"; }}
  details.cite > summary:hover {{ background:{LINK_DIM}; }}
  details.cite > summary::-webkit-details-marker {{ display:none; }}
  details.cite[open] > summary {{ background:{LINK}; color:#000; }}
  details.cite > div {{ margin-top:6px; max-width:680px; background:#050505; border:1px solid {LINK_DIM};
      padding:10px 12px; font-size:.72rem; line-height:1.55; color:{TEXT}; }}
  details.cite code {{ white-space:pre-wrap; word-break:break-all; color:{ACCENT}; background:transparent; font-size:.68rem; }}

  /* ---------- risk diffs ---------- */
  .tag {{ display:inline-block; font-size:.62rem; font-weight:600; letter-spacing:.1em; padding:1px 6px; margin-right:8px; color:#000; }}
  .tag.new {{ background:{NEWC}; }} .tag.rew {{ background:{ACCENT}; }}
  .tag.res {{ background:{MUTED}; }} .tag.rem {{ background:{NEG}; }}
  .risk {{ background:{PANEL}; border:1px solid {BORDER}; padding:10px 14px; margin-bottom:10px; line-height:1.6;
      font-size:.8rem; color:{TEXT}; }}
  .risk.new {{ border-left:2px solid {NEWC}; }} .risk.rem {{ border-left:2px solid {NEG}; }}
  .risk.rew {{ border-left:2px solid {ACCENT}; }}
  .risk .hd {{ color:{MUTED}; font-size:.68rem; margin-bottom:6px; }}
  ins.add {{ text-decoration:none; color:#000; background:{POS}; padding:0 2px; }}
  del.cut {{ color:{NEG}; }}
  mark {{ background:{ACCENT}; color:#000; }}
  .pill {{ display:inline-block; border:1px solid {BORDER}; background:{PANEL}; padding:8px 14px; margin:0 6px 6px 0; }}
  .pill b {{ font-size:1.3rem; display:block; font-weight:600; }}
  .pill span {{ color:{MUTED}; font-size:.64rem; letter-spacing:.1em; text-transform:uppercase; }}

  /* ---------- sidebar & inputs ---------- */
  [data-testid="stSidebar"] {{ background:#050505; border-right:1px solid {BORDER}; }}
  [data-testid="stSidebar"] label p, [data-testid="stWidgetLabel"] p {{ font-size:.66rem; letter-spacing:.12em;
      text-transform:uppercase; color:{MUTED}; }}
  [data-baseweb="select"] > div, [data-testid="stTextInput"] > div > div {{ background:#000 !important;
      border:1px solid {BORDER} !important; border-radius:0 !important; }}
  [data-baseweb="select"] > div:focus-within, [data-testid="stTextInput"] > div > div:focus-within {{ border-color:{ACCENT} !important; }}
  [data-baseweb="popover"] li[aria-selected="true"] {{ background:#1A1400 !important; color:{ACCENT} !important; }}
  [data-testid="stDownloadButton"] button {{ background:#000 !important; color:{ACCENT} !important;
      border:1px solid {ACCENT} !important; border-radius:0 !important; font-size:.74rem !important; }}
  [data-testid="stDownloadButton"] button:hover {{ background:{ACCENT} !important; color:#000 !important; }}
  [data-testid="stDownloadButton"] button p {{ font-size:.74rem; text-transform:uppercase; letter-spacing:.08em; }}
  [data-baseweb="tag"] {{ background:#1A1400 !important; border-radius:0 !important; }}
  [data-baseweb="tag"] span {{ color:{ACCENT} !important; }}

  /* ---------- tabs ---------- */
  [data-baseweb="tab-list"] {{ gap:0; border-bottom:1px solid {BORDER}; }}
  [data-baseweb="tab"] {{ background:transparent !important; border-radius:0; padding:8px 16px;
      border-right:1px solid {BORDER} !important; }}
  [data-baseweb="tab"] p {{ font-size:.74rem; font-weight:600; color:{MUTED}; text-transform:uppercase; letter-spacing:.1em; }}
  [data-baseweb="tab"][aria-selected="true"] {{ background:{PANEL} !important; }}
  [data-baseweb="tab"][aria-selected="true"] p {{ color:{ACCENT}; }}
  [data-baseweb="tab-highlight"] {{ background:{ACCENT} !important; height:2px !important; }}
  [data-baseweb="tab-border"] {{ background:transparent !important; }}
  [data-testid="stExpander"] details {{ background:{PANEL}; border:1px solid {BORDER} !important; border-radius:0; }}
  [data-testid="stDataFrame"] {{ border:1px solid {BORDER}; }}
  [data-testid="stMarkdownContainer"] table td, [data-testid="stMarkdownContainer"] table th {{
      border-color:{BORDER} !important; font-size:.72rem; }}

  @media (max-width: 900px) {{
    .bar > div {{ padding:6px 10px; }}
    .bar .grow {{ display:none; }}
    .bar .stat {{ border-left:none; border-top:1px solid {BORDER}; width:100%; }}
    .co-head .tk {{ font-size:1.7rem; }}
  }}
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
    st.markdown(f"<div style='color:{ACCENT};font-weight:600;letter-spacing:.3em;font-size:.9rem'>LUMEN</div>"
                f"<div style='color:{MUTED};font-size:0.66rem;margin:2px 0 14px;text-transform:uppercase;"
                f"letter-spacing:.08em'>SEC EDGAR terminal · {len(tickers)} US large caps</div>", unsafe_allow_html=True)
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
check_md = read(os.path.join(tdir, "check_report.md"))
risk = read_json(os.path.join(tdir, "risk_factor_changes.json"))
entry = companies.get(ticker, {})
docs = {d["role"]: d for d in (manifest or {}).get("documents", [])}
smap = source_map(brief_md, manifest)

m = re.search(r"Result: (PASS|FAIL)", check_md or "")
check_result = m.group(1) if m else None

with st.sidebar:
    def mrow(k, v):
        return f"<div class='row'><span class='k'>{esc(k)}</span><span class='v'>{esc(v)}</span></div>"
    k10, q10, er = docs.get("annual_latest", {}), docs.get("quarterly_latest", {}), docs.get("earnings_release", {})
    st.markdown("<div class='meta-card'>"
                + mrow("Latest 10-K filed", k10.get("filing_date", NOT_FOUND))
                + mrow("10-K period end", k10.get("report_date", NOT_FOUND))
                + mrow("Latest 10-Q filed", q10.get("filing_date", NOT_FOUND))
                + mrow("10-Q period end", q10.get("report_date", NOT_FOUND))
                + mrow("Earnings release", er.get("filing_date", NOT_FOUND))
                + "</div>", unsafe_allow_html=True)
    st.write("")
    if rows:
        st.download_button("⬇ financials.csv", data=read(os.path.join(tdir, "financials.csv")),
                           file_name=f"{ticker}_financials.csv", mime="text/csv", width="stretch")
    if brief_md:
        st.download_button("⬇ brief.md", data=brief_md, file_name=f"{ticker}_brief.md",
                           mime="text/markdown", width="stretch")
    st.markdown(f"<div style='color:{MUTED};font-size:0.74rem;margin-top:14px'>SEC EDGAR data only · "
                "not investment advice</div>", unsafe_allow_html=True)

# ----------------------------------------------------------------- status bar
if check_result == "PASS":
    stat = "<span class='st-pass' title='Every number, date, quote and snippet traced to its SEC source'>● SOURCE-TRACED · CHECK.PY PASS</span>"
elif check_result == "FAIL":
    stat = "<span class='st-fail'>● CHECK.PY FAIL</span>"
else:
    stat = "<span class='st-none'>○ NOT YET GENERATED</span>"
st.markdown(f"""
<div class="bar" role="banner">
  <div class="brand">LUMEN</div>
  <div><span class="k">Ticker</span><span class="v">{esc(ticker)}</span></div>
  <div><span class="k">Sector</span><span class="v">{esc(entry.get('sector', '') or NOT_FOUND)}</span></div>
  <div><span class="k">Source</span><span class="v">SEC EDGAR</span></div>
  <div class="grow"></div>
  <div class="stat">{stat}</div>
</div>""", unsafe_allow_html=True)

if not manifest or not rows:
    st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span></div>", unsafe_allow_html=True)
    st.info(f"No output for {ticker} yet. It is generated by the daily run "
            f"(`python3 run_all.py --all`)." + (f" Last error: {entry['error']}" if entry.get("error") else ""))
    st.stop()

st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span><span class='nm'>{esc(manifest['company'])}</span>"
            f"<span class='chip'>CIK {esc(manifest.get('cik', ''))}</span></div>", unsafe_allow_html=True)
st.markdown("<div class='note'>Automated from SEC filings · 10-Q and release figures unaudited · not investment advice · "
            "click any [R#] / [S#] tag for its source</div>", unsafe_allow_html=True)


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
        title=dict(text=title.upper(), font=dict(size=12, color=ACCENT, family="JetBrains Mono, monospace"), x=0.01),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT, family="JetBrains Mono, monospace", size=11),
        barmode="group", bargap=0.32, bargroupgap=0.1, height=340,
        margin=dict(l=10, r=10, t=44, b=40),
        legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="center", x=0.5, bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(gridcolor=GRID, zerolinecolor=GRID, tickprefix="$", ticksuffix="B", tickformat=",.0f",
                   tickfont=dict(size=10, color=MUTED)),
        xaxis=dict(gridcolor="rgba(0,0,0,0)", linecolor=BORDER, tickfont=dict(color=TEXT, size=11)),
        hoverlabel=dict(bgcolor="#000000", bordercolor=ACCENT,
                        font=dict(color=TEXT, family="JetBrains Mono, monospace", size=11)))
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
        fig.add_bar(name="Prior-year quarter", x=x, y=b, marker_color=PRIOR, marker_line_width=0, hovertext=hb,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        fig.add_bar(name="Latest quarter", x=x, y=a, marker_color=ACCENT, marker_line_width=0, hovertext=ha,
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
        fig.add_bar(name="One year earlier", x=x, y=b, marker_color=PRIOR, marker_line_width=0, hovertext=hb,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        fig.add_bar(name=f"As of {asof}", x=x, y=a, marker_color=ACCENT, marker_line_width=0, hovertext=ha,
                    hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
        st.plotly_chart(plot_layout(fig, f"Balance sheet snapshot ({'10-Q' if bs_new.startswith('q') else '10-K'}, $B)"),
                        width="stretch", config={"displayModeBar": False})
    else:
        st.markdown("<div class='card'>Balance sheet: not found in XBRL facts.</div>", unsafe_allow_html=True)

# ----------------------------------------------------------------- tabs
if check_result == "FAIL":
    fails = re.findall(r"^- (\[.*)$", (check_md or "").split("## Warnings")[0], re.M)
    st.error("check.py found untraceable items for this company:\n\n" + "\n".join(f"- {f}" for f in fails))

t1, t2, t3 = st.tabs(["Executive Brief", "Financials & Audit Trail", "Item 1A Risk Diffs"])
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
                "the prior 10-K.")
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
