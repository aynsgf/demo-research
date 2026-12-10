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

# LUMEN palette, monochrome: black ground, a stepped staircase of greys, chrome highlights, hairlines.
BG, TEXT = "#000000", "#FFFFFF"
P1, P2, P3, P4 = "#0C0C0C", "#191919", "#262626", "#343434"   # tonal panel staircase
STONE, MUTED, FAINT = "#B4B4B4", "#7E7E7E", "#565656"
HAIR, HAIR_SOFT = "#2A2A2A", "rgba(255,255,255,0.09)"
SER_A, SER_B = "#FFFFFF", "#6E6E6E"   # chart series: ordered light -> dark, never colour alone
POS, NEG = "#FFFFFF", "#8A8A8A"       # variance reads from the glyph, not from hue
GRID = "rgba(255,255,255,0.08)"
WIDE = "'Archivo Wide', 'Arial Narrow', Impact, sans-serif"   # expanded techno caps: headings, figures
SANS = "'Space Grotesk', -apple-system, 'Segoe UI', sans-serif"
MONO = "'JetBrains Mono', ui-monospace, Menlo, monospace"     # verbatim snippets only
FONT_DIR = "app/static/fonts"  # served by Streamlit static serving (see config.toml)

st.set_page_config(page_title="LUMEN — SEC EDGAR Intelligence", page_icon="◼", layout="wide",
                   initial_sidebar_state="auto")


def _font_faces():
    faces = "".join(
        f"@font-face {{ font-family:'Space Grotesk'; font-style:normal; font-weight:{w}; font-display:swap; "
        f"src:url('{FONT_DIR}/space-grotesk-latin-{w}-normal.woff2') format('woff2'); }}" for w in (300, 400, 500))
    faces += "".join(
        f"@font-face {{ font-family:'JetBrains Mono'; font-style:normal; font-weight:{w}; font-display:swap; "
        f"src:url('{FONT_DIR}/jetbrains-mono-latin-{w}-normal.woff2') format('woff2'); }}" for w in (400, 500))
    # One variable face carries the width axis; the headings ask for the expanded cut.
    faces += (f"@font-face {{ font-family:'Archivo Wide'; font-style:normal; font-weight:100 900; "
              f"font-stretch:62% 125%; font-display:swap; "
              f"src:url('{FONT_DIR}/archivo-wdth.woff2') format('woff2-variations'); }}")
    return faces


st.markdown("<style>" + _font_faces() + f"""
  html, body, [data-testid="stApp"] {{ background:{BG}; color:{TEXT}; font-family:{SANS}; }}
  [data-testid="stAppViewContainer"] {{ background:
      radial-gradient(1100px 620px at 78% -8%, rgba(255,255,255,.055), transparent 62%),
      radial-gradient(900px 500px at 4% 102%, rgba(255,255,255,.035), transparent 60%), {BG}; }}
  [data-testid="stHeader"] {{ background:transparent; }}
  /* hide Streamlit's own menu and deploy buttons, but keep the toolbar itself: on a phone it holds
     the button that opens the sidebar (sector and company pickers) */
  [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"],
  [data-testid="stDecoration"], #MainMenu, footer {{ display:none !important; }}
  [data-testid="stToolbar"] {{ background:transparent; }}
  [data-testid="stExpandSidebarButton"] {{ display:inline-flex !important; align-items:center; gap:8px; height:auto;
      padding:7px 15px 7px 10px; border-radius:0; background:{P2} !important; border:1px solid {HAIR};
      color:{TEXT} !important; }}
  [data-testid="stExpandSidebarButton"]::after {{ content:"Companies"; font-family:{WIDE}; font-size:.64rem;
      font-weight:500; font-stretch:118%; letter-spacing:.2em; text-transform:uppercase; color:{TEXT}; }}
  .block-container {{ padding-top:1rem; padding-bottom:5rem; max-width:1520px; }}
  p, li, label, span, div {{ font-family:{SANS}; }}
  p, li {{ font-size:.92rem; font-weight:300; line-height:1.65; }}
  em, i {{ font-style:normal; }}
  h1, h2, h3, h4, h5 {{ font-family:{WIDE} !important; font-style:normal !important; color:{TEXT}; }}
  h1 *, h2 *, h3 *, h4 *, h5 * {{ font-family:inherit !important; }}
  /* headings: expanded uppercase, a hairline running off to the right, a dither mark at the end */
  [data-testid="stMarkdownContainer"] h4 {{ display:flex; align-items:center; gap:16px; font-size:.78rem;
      font-weight:500; font-stretch:122%; letter-spacing:.18em; text-transform:uppercase; color:{TEXT};
      margin:.2rem 0 1rem; padding:0; }}
  [data-testid="stMarkdownContainer"] h4::after {{ content:""; flex:1; height:1px; background:{HAIR}; }}
  [data-testid="stMarkdownContainer"] h5 {{ font-size:.7rem; font-weight:500; font-stretch:118%; letter-spacing:.18em;
      text-transform:uppercase; color:{MUTED}; margin-top:1.3rem; padding:0; }}
  code, pre {{ font-family:{MONO} !important; }}
  a {{ color:{TEXT}; text-decoration:none; border-bottom:1px solid {HAIR}; }}
  a:hover {{ border-bottom-color:{TEXT}; }}
  .mono {{ font-variant-numeric:tabular-nums; }}
  .lbl-wide {{ font-family:{WIDE}; font-size:.64rem; font-weight:500; font-stretch:118%; letter-spacing:.2em;
      text-transform:uppercase; color:{MUTED}; }}

  /* ---------- masthead: framed black plate, chrome object, mesh field, oversized caps ---------- */
  .st-key-plate {{ position:relative; border:1px solid {HAIR}; background:
      radial-gradient(760px 400px at 50% 6%, rgba(255,255,255,.07), transparent 66%), {P1};
      padding:16px 26px 26px; margin:0 0 16px; overflow:hidden; }}
  .plate-nav {{ display:flex; justify-content:space-between; gap:16px; position:relative; z-index:3; }}
  .plate-nav .lbl-wide {{ color:{FAINT}; }}
  .plate-body {{ position:relative; z-index:3; display:flex; align-items:flex-end; justify-content:space-between;
      gap:30px; flex-wrap:wrap; margin-top:12px; }}
  .plate-mesh {{ position:absolute; inset:0; z-index:1; pointer-events:none; }}
  .plate-mesh svg {{ width:100%; height:100%; }}
  .chrome {{ position:absolute; z-index:2; right:7%; top:-6%; width:300px; height:300px; pointer-events:none; }}
  .plate .ident {{ display:flex; align-items:center; gap:12px; }}
  .plate .ident .word {{ font-family:{WIDE}; font-weight:500; font-stretch:122%; font-size:.86rem;
      letter-spacing:.34em; margin-right:-.34em; color:{TEXT}; }}
  .plate .tk {{ font-family:{WIDE}; font-weight:500; font-stretch:125%; font-size:clamp(2rem, 4.4vw, 3.6rem);
      line-height:1.02; letter-spacing:.01em; text-transform:uppercase; color:{TEXT}; margin:26px 0 0; }}
  .plate .nm {{ font-family:{SANS}; font-size:1rem; font-weight:300; color:{STONE}; margin-top:10px; max-width:48ch; }}
  .plate .rule {{ display:flex; align-items:center; gap:14px; margin-top:18px; }}
  .plate .rule .ln {{ flex:1; height:1px; background:{HAIR}; min-width:40px; }}
  .plate .facts {{ display:flex; gap:10px 28px; flex-wrap:wrap; align-items:center; }}
  .fact {{ font-family:{WIDE}; font-size:.62rem; font-weight:500; font-stretch:115%; letter-spacing:.18em;
      text-transform:uppercase; color:{MUTED}; white-space:nowrap; }}
  .fact.ok {{ color:{TEXT}; }} .fact.bad {{ color:{TEXT}; border-bottom:1px solid {TEXT}; }}
  .dither {{ display:inline-block; width:24px; height:8px; vertical-align:middle; }}

  /* ---------- section rail ---------- */
  .st-key-nav {{ border-top:1px solid {HAIR}; border-bottom:1px solid {HAIR}; margin:0 0 26px; }}
  .st-key-nav [data-testid="stRadio"] > label {{ display:none; }}
  .st-key-nav [role="radiogroup"] {{ gap:0 44px; flex-wrap:wrap; }}
  .st-key-nav [data-testid="stRadioOption"] {{ margin:0 0 -1px; padding:13px 0 12px;
      border-bottom:1px solid transparent; cursor:pointer; }}
  .st-key-nav [data-testid="stRadioOption"] > div {{ padding:0; }}
  .st-key-nav [data-testid="stRadioOption"] > div > div:first-child {{ display:none; }}
  .st-key-nav [data-testid="stRadioOption"] p {{ font-family:{WIDE}; font-size:.66rem; font-weight:500;
      font-stretch:118%; letter-spacing:.2em; text-transform:uppercase; color:{FAINT}; white-space:nowrap; }}
  .st-key-nav [data-testid="stRadioOption"]:hover p {{ color:{STONE}; }}
  .st-key-nav [data-testid="stRadioOption"][data-selected="true"] {{ border-bottom-color:{TEXT}; }}
  .st-key-nav [data-testid="stRadioOption"][data-selected="true"] p {{ color:{TEXT}; }}

  .note {{ color:{MUTED}; font-size:.8rem; font-weight:300; margin:0 0 16px; }}
  .period {{ font-family:{WIDE}; color:{MUTED}; font-size:.62rem; font-weight:500; font-stretch:115%;
      letter-spacing:.18em; text-transform:uppercase; margin:0 0 12px; }}
  .period b {{ color:{TEXT}; font-weight:500; font-variant-numeric:tabular-nums; }}

  /* ---------- figures: the stepped tonal panels of the reference ---------- */
  .kpi {{ position:relative; padding:20px 20px 18px; height:100%; margin-bottom:20px; box-sizing:border-box;
      max-width:100%; overflow:hidden; overflow-wrap:anywhere; }}
  .kpi.t1 {{ background:{P1}; }} .kpi.t2 {{ background:{P2}; }}
  .kpi.t3 {{ background:{P3}; }} .kpi.t4 {{ background:{P4}; }}
  .kpi .lbl {{ font-family:{WIDE}; color:{STONE}; font-size:.6rem; font-weight:500; font-stretch:115%;
      letter-spacing:.2em; text-transform:uppercase; }}
  .kpi .val {{ font-family:{WIDE}; font-weight:500; font-stretch:122%; font-variant-numeric:tabular-nums;
      font-size:2.1rem; color:{TEXT}; margin:14px 0 12px; line-height:1; }}
  .kpi .bar {{ height:1px; background:rgba(255,255,255,.3); margin:0 0 12px; }}
  .kpi .meta {{ color:{STONE}; font-size:.74rem; font-weight:300; margin-top:10px; }}
  .kpi .dither {{ position:absolute; right:16px; bottom:16px; opacity:.55; }}
  .yoy {{ display:inline-block; font-family:{SANS}; font-variant-numeric:tabular-nums; font-size:.8rem;
      font-weight:400; }}
  .yoy.pos {{ color:{POS}; }} .yoy.neg {{ color:{NEG}; }} .yoy.na {{ color:{MUTED}; }}

  /* ---------- plates ---------- */
  .card {{ background:{P1}; border:1px solid {HAIR}; padding:18px 22px; margin-bottom:14px; color:{STONE};
      box-sizing:border-box; max-width:100%; overflow-wrap:anywhere; }}
  .meta-card {{ background:{P1}; border:1px solid {HAIR}; padding:4px 14px; font-size:.82rem; margin-bottom:18px; }}
  .meta-card .row {{ display:flex; justify-content:space-between; gap:10px; padding:9px 0;
      border-bottom:1px solid {HAIR_SOFT}; }}
  .meta-card .row:last-child {{ border-bottom:none; }}
  .meta-card .k {{ color:{MUTED}; font-weight:300; }}
  .meta-card .v {{ color:{TEXT}; font-variant-numeric:tabular-nums; }}
  .quote {{ background:{P1}; border:1px solid {HAIR}; border-left:2px solid {TEXT}; padding:16px 20px;
      margin:0 0 14px; font-size:.98rem; font-weight:300; line-height:1.62; color:{TEXT}; overflow-wrap:anywhere; }}
  .take {{ padding:13px 0; border-bottom:1px solid {HAIR_SOFT}; line-height:1.65; font-size:.92rem; font-weight:300;
      color:{STONE}; overflow-wrap:anywhere; }}

  /* ---------- citation badges ---------- */
  details.cite {{ display:inline-block; margin:0 2px; vertical-align:baseline; }}
  details.cite[open] {{ display:block; margin:8px 0 12px; }}
  details.cite > summary {{ list-style:none; cursor:pointer; display:inline-block; font-family:{WIDE};
      font-size:.56rem; font-weight:500; font-stretch:112%; letter-spacing:.14em; color:{STONE};
      border:1px solid {HAIR}; background:{P2}; padding:2px 7px; vertical-align:1px; }}
  details.cite > summary:hover {{ color:{TEXT}; border-color:{TEXT}; }}
  details.cite > summary::-webkit-details-marker {{ display:none; }}
  details.cite[open] > summary {{ background:{TEXT}; color:{BG}; border-color:{TEXT}; }}
  details.cite > div {{ margin-top:8px; max-width:660px; box-sizing:border-box; background:{P2};
      border:1px solid {HAIR}; padding:14px 16px; font-size:.82rem; font-weight:300; line-height:1.6;
      color:{STONE}; overflow-wrap:anywhere; }}
  details.cite code {{ white-space:pre-wrap; word-break:break-all; color:{TEXT}; background:rgba(255,255,255,.06);
      font-size:.72rem; padding:1px 4px; }}

  /* ---------- risk diffs ---------- */
  .tag {{ display:inline-block; font-family:{WIDE}; font-size:.54rem; font-weight:500; font-stretch:115%;
      letter-spacing:.18em; padding:2px 8px; margin-right:12px; border:1px solid currentColor; }}
  .tag.new {{ color:{TEXT}; background:{TEXT}; -webkit-text-fill-color:{BG}; }}
  .tag.rew {{ color:{STONE}; }} .tag.res {{ color:{FAINT}; }} .tag.rem {{ color:{MUTED}; }}
  .risk {{ background:{P1}; border:1px solid {HAIR}; padding:18px 22px; margin-bottom:14px; line-height:1.65;
      font-size:.9rem; font-weight:300; color:{STONE}; box-sizing:border-box; max-width:100%; overflow-wrap:anywhere; }}
  .risk.new {{ border-left:2px solid {TEXT}; }} .risk.rem {{ border-left:2px solid {MUTED}; }}
  .risk.rew {{ border-left:2px solid {FAINT}; }}
  .risk .hd {{ color:{MUTED}; font-size:.72rem; margin-bottom:10px; }}
  ins.add {{ text-decoration:none; color:{BG}; background:{TEXT}; padding:0 3px; }}
  del.cut {{ color:{MUTED}; text-decoration:line-through; }}
  mark {{ background:rgba(255,255,255,.26); color:{TEXT}; }}
  .pill {{ display:inline-block; background:{P2}; padding:14px 30px 13px 18px; margin:0 8px 10px 0; }}
  .pill b {{ font-family:{WIDE}; font-weight:500; font-stretch:122%; font-variant-numeric:tabular-nums;
      font-size:1.7rem; display:block; color:{TEXT}; line-height:1.05; }}
  .pill span {{ font-family:{WIDE}; color:{MUTED}; font-size:.58rem; font-weight:500; font-stretch:115%;
      letter-spacing:.18em; text-transform:uppercase; }}

  /* ---------- catalysts: the reference's stat band and row table ---------- */
  .comp {{ display:grid; grid-template-columns:auto minmax(0,1fr); align-items:center; gap:12px 36px;
      background:{P2}; padding:22px 26px; margin:0 0 16px; box-sizing:border-box; max-width:100%; }}
  .comp > div {{ min-width:0; }}
  .comp .big {{ font-family:{WIDE}; font-weight:500; font-stretch:125%; font-variant-numeric:tabular-nums;
      font-size:3rem; line-height:1; white-space:nowrap; color:{TEXT}; }}
  .comp .big small {{ font-family:{SANS}; font-size:1rem; font-weight:300; color:{MUTED}; }}
  .comp .lbl {{ font-family:{WIDE}; color:{STONE}; font-size:.6rem; font-weight:500; font-stretch:115%;
      letter-spacing:.2em; text-transform:uppercase; }}
  .comp .sub {{ color:{MUTED}; font-size:.82rem; font-weight:300; margin-top:10px; overflow-wrap:anywhere; }}
  .meter {{ display:inline-flex; gap:4px; vertical-align:middle; flex-wrap:wrap; }}
  .meter i {{ display:inline-block; width:14px; height:24px; background:rgba(255,255,255,.12); }}
  .cat {{ position:relative; background:{P1}; border:1px solid {HAIR}; margin-bottom:12px; padding:18px 22px;
      box-sizing:border-box; max-width:100%; overflow-wrap:anywhere; }}
  .cat::before {{ content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background:var(--lvl); }}
  .cat * {{ min-width:0; }}
  .cat .hd {{ display:grid; grid-template-columns:minmax(0,1fr) auto; gap:6px 20px; align-items:baseline; }}
  .cat .hd .ev {{ font-family:{WIDE}; font-size:.86rem; font-weight:500; font-stretch:118%; letter-spacing:.12em;
      text-transform:uppercase; color:{TEXT}; line-height:1.45; }}
  .cat .hd .sc {{ font-family:{WIDE}; font-variant-numeric:tabular-nums; font-weight:500; font-stretch:122%;
      font-size:1.5rem; color:{TEXT}; white-space:nowrap; line-height:1; }}
  .cat .hd .sc small {{ font-family:{SANS}; font-size:.78rem; font-weight:300; color:{MUTED}; }}
  .cat .dt {{ font-family:{SANS}; color:{MUTED}; font-size:.74rem; font-weight:300; letter-spacing:.1em;
      text-transform:uppercase; margin-top:8px; }}
  .cat .q {{ margin-top:12px; font-size:.92rem; font-weight:300; line-height:1.65; color:{STONE}; }}
  .play {{ margin-top:16px; padding-top:12px; border-top:1px solid {HAIR_SOFT}; font-size:.86rem; }}
  .play .g {{ font-family:{WIDE}; color:{STONE}; margin-bottom:6px; font-size:.58rem; font-weight:500;
      font-stretch:115%; letter-spacing:.2em; text-transform:uppercase; }}
  .play ul {{ margin:0; padding-left:18px; }}
  .play li {{ margin:2px 0; line-height:1.6; color:{STONE}; font-weight:300; }}
  .card.routine {{ color:{TEXT}; border-left:2px solid {TEXT}; font-weight:400; }}
  .card.rules {{ font-size:.84rem; font-weight:300; line-height:1.8; color:{STONE}; }}

  /* ---------- sidebar, inputs, tables ---------- */
  [data-testid="stSidebar"] {{ background:{P1}; border-right:1px solid {HAIR}; }}
  [data-testid="stSidebar"] label p, [data-testid="stWidgetLabel"] p {{ font-family:{WIDE}; font-size:.6rem;
      font-weight:500; font-stretch:115%; letter-spacing:.2em; text-transform:uppercase; color:{MUTED}; }}
  [data-baseweb="select"] > div {{ background:{P2} !important; border-color:{HAIR} !important;
      border-radius:0 !important; }}
  [data-baseweb="select"] > div:focus-within {{ border-color:{TEXT} !important; box-shadow:none !important; }}
  [data-testid="stDownloadButton"] button {{ background:{P2} !important; color:{TEXT} !important;
      border:1px solid {HAIR} !important; border-radius:0 !important; }}
  [data-testid="stDownloadButton"] button p {{ font-family:{WIDE}; font-size:.6rem; font-weight:500;
      font-stretch:115%; letter-spacing:.2em; text-transform:uppercase; }}
  [data-testid="stDownloadButton"] button:hover {{ background:{TEXT} !important; color:{BG} !important;
      border-color:{TEXT} !important; }}
  [data-baseweb="tag"] {{ background:{P3} !important; border-radius:0 !important; }}
  [data-baseweb="tag"] span {{ color:{TEXT} !important; }}
  [data-testid="stExpander"] details {{ background:{P1}; border:1px solid {HAIR} !important; border-radius:0; }}
  [data-testid="stExpander"] summary p {{ font-family:{WIDE}; font-size:.62rem; font-weight:500; font-stretch:115%;
      letter-spacing:.2em; text-transform:uppercase; }}
  [data-testid="stDataFrame"] {{ border:1px solid {HAIR}; border-radius:0; overflow:hidden; }}
  [data-testid="stCaptionContainer"] p {{ color:{MUTED}; font-size:.78rem; }}
  [data-testid="stTextInput"] input {{ border-radius:0 !important; background:{P2} !important; }}
  [data-testid="stPlotlyChart"] {{ background:{P1}; border:1px solid {HAIR}; padding:8px 10px 0;
      box-sizing:border-box; }}

  @media (max-width: 900px) {{
    .st-key-plate {{ margin-top:46px; padding:14px 16px 20px; }}
    .plate-nav .lbl-wide:nth-child(n+2):nth-child(-n+3) {{ display:none; }}
    .chrome {{ width:150px; height:150px; right:-6%; top:-4%; opacity:.85; }}
    .plate .tk {{ font-size:2rem; margin-top:18px; }}
    .plate-body {{ gap:16px; }}
    .st-key-nav [role="radiogroup"] {{ display:grid; grid-template-columns:1fr 1fr; gap:0 12px; }}
    .st-key-nav [data-testid="stRadioOption"] {{ padding:11px 0; }}
    .st-key-nav [data-testid="stRadioOption"] p {{ font-size:.56rem; letter-spacing:.1em; white-space:normal; }}
    .comp {{ grid-template-columns:1fr; padding:18px 16px; }}
    .cat {{ padding:16px 16px 18px; }}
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


import math


def _mark():
    """Monogram: a filled quadrant inside a square rule grid."""
    return (f"<svg class='mk' viewBox='0 0 34 34' width='34' height='34' aria-hidden='true'>"
            f"<g fill='none' stroke='{TEXT}' stroke-width='1'><rect x='.5' y='.5' width='33' height='33'/>"
            f"<line x1='12' y1='0' x2='12' y2='34'/><line x1='0' y1='22' x2='34' y2='22'/></g>"
            f"<rect x='12' y='22' width='22' height='12' fill='{TEXT}'/></svg>")


def _dither(w=6, h=2, px=4):
    """Checkerboard dither mark: the small chequered tick used throughout the reference."""
    sq = "".join(f"<rect x='{c * px}' y='{r * px}' width='{px}' height='{px}'/>"
                 for r in range(h) for c in range(w) if (r + c) % 2 == 0)
    return (f"<svg class='dither' viewBox='0 0 {w * px} {h * px}' width='{w * px}' height='{h * px}' "
            f"aria-hidden='true'><g fill='{TEXT}'>{sq}</g></svg>")


def _blob_path(cx, cy, r, lobes, wob, phase, k=0.36):
    """A closed organic curve: a circle whose radius is modulated, drawn as smooth cubic segments."""
    n = 72
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        rad = r * (1 + wob * (math.sin(lobes * a + phase) * 0.6 + math.sin((lobes + 2) * a - phase * 1.7) * 0.4))
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    d = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(n):  # Catmull-Rom -> cubic Bezier, so the outline stays liquid-smooth
        p0, p1 = pts[(i - 1) % n], pts[i]
        p2, p3 = pts[(i + 1) % n], pts[(i + 2) % n]
        d.append(f"C{p1[0] + (p2[0] - p0[0]) * k:.1f},{p1[1] + (p2[1] - p0[1]) * k:.1f} "
                 f"{p2[0] - (p3[0] - p1[0]) * k:.1f},{p2[1] - (p3[1] - p1[1]) * k:.1f} "
                 f"{p2[0]:.1f},{p2[1]:.1f}")
    return " ".join(d) + "Z"


def _chrome(seed=0):
    """Liquid-chrome object: one organic silhouette banded with a hard-stop metal gradient.

    Ornament only, drawn in code — it carries no figure from any filing.
    """
    stops = [(0, "#0A0A0A"), (8, "#6E6E6E"), (16, "#F4F4F4"), (26, "#8C8C8C"), (34, "#1A1A1A"),
             (44, "#D8D8D8"), (54, "#FFFFFF"), (60, "#5A5A5A"), (70, "#0F0F0F"), (80, "#C4C4C4"),
             (88, "#747474"), (100, "#060606")]
    grad = "".join(f"<stop offset='{o}%' stop-color='{c}'/>" for o, c in stops)
    body = _blob_path(110, 108, 68, 3, 0.26, 0.6 + seed)
    inner = _blob_path(104, 96, 36, 4, 0.3, 2.1 + seed)
    hi = _blob_path(92, 80, 17, 3, 0.26, 4.2 + seed)
    return (f"<svg class='chrome' viewBox='0 0 220 220' aria-hidden='true'>"
            f"<defs><linearGradient id='cr' x1='.12' y1='0' x2='.88' y2='1'>{grad}</linearGradient>"
            f"<radialGradient id='sp' cx='.36' cy='.3' r='.5'>"
            f"<stop offset='0' stop-color='#FFFFFF' stop-opacity='.95'/>"
            f"<stop offset='1' stop-color='#FFFFFF' stop-opacity='0'/></radialGradient></defs>"
            f"<path d='{body}' fill='url(#cr)'/>"
            f"<path d='{inner}' fill='url(#cr)' opacity='.55' transform='rotate(142 110 108)'/>"
            f"<path d='{hi}' fill='url(#sp)'/></svg>")


def _mesh():
    """Wireframe contour field: nested hairline curves, the topographic texture of the reference."""
    layers = []
    for i in range(13):
        t = i / 12
        path = _blob_path(300 + i * 7, 150 - i * 3, 52 + i * 11, 3, 0.2 + t * 0.12, 0.8 + i * 0.42)
        layers.append(f"<path d='{path}' fill='none' stroke='#FFFFFF' stroke-width='.55' "
                      f"opacity='{0.16 - i * 0.009:.3f}'/>")
    rings = "".join(f"<circle cx='{cx}' cy='96' r='{r}' fill='none' stroke='#FFFFFF' stroke-width='.6' "
                    f"opacity='.07'/>" for cx, r in ((210, 150), (600, 150), (980, 150)))
    cross = ("<line x1='0' y1='96' x2='1200' y2='96' stroke='#FFFFFF' stroke-width='.6' opacity='.06'/>"
             "<line x1='600' y1='0' x2='600' y2='320' stroke='#FFFFFF' stroke-width='.6' opacity='.06'/>")
    return (f"<div class='plate-mesh'><svg viewBox='0 0 1200 320' preserveAspectRatio='none' "
            f"aria-hidden='true'>{rings}{cross}{''.join(layers)}</svg></div>")


MONOGRAM = _mark()

# ----------------------------------------------------------------- sidebar
with st.sidebar:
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
catalysts = read_json(os.path.join(tdir, "catalysts.json"))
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
                + mrow("10-K filed", k10.get("filing_date", NOT_FOUND))
                + mrow("10-Q filed", q10.get("filing_date", NOT_FOUND))
                + mrow("Earnings release filed", er.get("filing_date", NOT_FOUND))
                + "</div>", unsafe_allow_html=True)
    if rows:
        st.download_button("⬇ financials.csv", data=read(os.path.join(tdir, "financials.csv")),
                           file_name=f"{ticker}_financials.csv", mime="text/csv", width="stretch")
    if brief_md:
        st.download_button("⬇ brief.md", data=brief_md, file_name=f"{ticker}_brief.md",
                           mime="text/markdown", width="stretch")

# ----------------------------------------------------------------- navbar
status = {"PASS": ("check.py PASS", "ok"), "FAIL": ("check.py FAIL", "bad")}.get(
    check_result, ("not yet generated", ""))
SECTIONS = ["Executive Brief", "Financials & Audit Trail", "Item 1A Risk Diffs", "IB Catalysts & Playbook"]
def hero(tk, name, bits, status=None):
    """Masthead plate: tiny nav row, mesh field, chrome object, then the company in expanded caps."""
    facts = "".join(f"<span class='fact'>{esc(b)}</span>" for b in bits if b)
    if status:
        text, cls = status
        facts += f"<span class='fact {cls}'>{esc(text)}</span>"
    steps = "".join(f"<span class='lbl-wide'>{w}</span>" for w in ("Measure", "Analyze", "Implement", "Verify"))
    with st.container(key="plate"):
        st.markdown(
            f"<div class='plate'>{_mesh()}{_chrome()}"
            f"<div class='plate-nav'>{steps}</div>"
            f"<div class='ident' style='position:relative;z-index:3;margin-top:18px'>{MONOGRAM}"
            f"<span class='word'>LUMEN</span></div>"
            f"<div class='plate-body'><div style='min-width:0'>"
            f"<div class='tk'>{esc(tk)}</div><div class='nm'>{esc(name)}</div>"
            f"<div class='rule'>{_dither()}<span class='ln'></span></div>"
            f"<div class='facts'>{facts}</div></div></div></div>", unsafe_allow_html=True)

if not manifest or not rows:
    hero(ticker, companies.get(ticker, {}).get("company", ""), [entry.get("sector", "")], status)
    st.info(f"No output for {ticker} yet. It is generated by the daily run "
            f"(`python3 run_all.py --all`)." + (f" Last error: {entry['error']}" if entry.get("error") else ""))
    st.stop()

hero(ticker, manifest["company"], [entry.get("sector", ""), f"CIK {manifest.get('cik', '')}"], status)
with st.container(key="nav"):
    section = st.radio("Section", SECTIONS, horizontal=True, label_visibility="collapsed", key="section")
st.markdown("<div class='note'>Automated from SEC filings · 10-Q and release figures unaudited · not investment "
            "advice · tap any <b>R#</b> / <b>S#</b> badge for its source</div>", unsafe_allow_html=True)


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


KPIS = [("Revenue", "Revenue"), ("Operating income", "Operating income"),
        ("Net income", "Net income"), ("Diluted EPS", "Diluted EPS")]
_q = next((r for m_, _ in KPIS for r in [find("quarterly_latest", m_, "quarter")] if r and r["value"] != NOT_FOUND), None)
q_end = _q["period_end"] if _q else ""
if q_end:
    st.markdown(f"<div class='period'>Latest quarter ended <b>{esc(q_end)}</b> (10-Q) · change vs the same quarter "
                "a year earlier</div>", unsafe_allow_html=True)
cols = st.columns(4)
for col, (metric, label) in zip(cols, KPIS):
    new = find("quarterly_latest", metric, "quarter")
    old = find("quarterly_prior_year", metric, "quarter")
    ch = change_row(new, old)
    if new and new["value"] != NOT_FOUND:
        val = compact(new["value"], new["units"])
        meta = "" if new["period_end"] == q_end else f"Quarter ended {new['period_end']}"
        cid = new["row_id"]
    else:
        val, meta, cid = NOT_FOUND, "No quarterly XBRL fact for this filing", new["row_id"] if new else ""
    if ch:
        pct = float(ch["value"])
        yoy = f"<span class='yoy {'pos' if pct >= 0 else 'neg'}'>{'▲' if pct >= 0 else '▼'} {pct:+.1f}%</span>"
        cids = f"{cid} {ch['row_id']}"
    else:
        yoy, cids = "<span class='yoy na'>change not found</span>", cid
    badges = " ".join(cite_html(c, rows_by_id, smap) for c in cids.split() if c)
    tone = f"t{list(KPIS).index((metric, label)) + 1}"  # the reference's staircase of panel greys
    col.markdown(f"<div class='kpi {tone}'><div class='lbl'>{esc(label)}</div><div class='val'>{esc(val)}</div>"
                 f"<div class='bar'></div>{yoy}<div class='meta'>{esc(meta)} {badges}</div>"
                 f"{_dither(3, 2, 4)}</div>", unsafe_allow_html=True)


# ----------------------------------------------------------------- charts
def plot_layout(fig, title):
    fig.update_layout(
        title=dict(text=title.upper(), font=dict(size=11, color=STONE, family="Archivo Wide, sans-serif"), x=0.0, y=0.98),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=STONE, family="Space Grotesk, sans-serif", size=12),
        barmode="group", bargap=0.42, bargroupgap=0.06, height=330, barcornerradius=0,
        margin=dict(l=10, r=10, t=38, b=50),
        legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="center", x=0.5, bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(gridcolor=GRID, zerolinecolor=GRID, tickprefix="$", ticksuffix="B", tickformat=",.0f",
                   tickfont=dict(family="Space Grotesk, sans-serif", size=11, color=MUTED)),
        xaxis=dict(gridcolor="rgba(0,0,0,0)", tickangle=0, tickfont=dict(color=TEXT, size=12),
                   showline=True, linecolor=HAIR),
        hoverlabel=dict(bgcolor=P2, bordercolor=TEXT,
                        font=dict(color=TEXT, family="Space Grotesk, sans-serif", size=12)))
    return fig


def bars(pairs, new_role, old_role, ptype):
    """pairs: [(metric, label)] -> x labels, latest/prior values in $B, hover text."""
    x, a, b, ha, hb = [], [], [], [], []
    for metric, lbl in pairs:
        n, o = find(new_role, metric, ptype), find(old_role, metric, ptype)
        if not n or n["value"] == NOT_FOUND:
            continue
        x.append(lbl.replace(" ", "<br>", 1))  # two short lines: no tilted labels on phones
        a.append(float(n["value"]) / 1e9)
        ha.append(f"{n['row_id']} · {display_value(n['value'], n['units'])} · {n['period_end']}")
        if o and o["value"] != NOT_FOUND:
            b.append(float(o["value"]) / 1e9)
            hb.append(f"{o['row_id']} · {display_value(o['value'], o['units'])} · {o['period_end']}")
        else:
            b.append(None)
            hb.append("not found")
    return x, a, b, ha, hb


def render_charts():
    c1, c2 = st.columns([1.15, 1])
    with c1:
        x, a, b, ha, hb = bars([("Revenue", "Revenue"), ("Operating income", "Operating income"),
                                ("Net income", "Net income")], "quarterly_latest", "quarterly_prior_year", "quarter")
        if x:
            fig = go.Figure()
            fig.add_bar(name="Prior-year quarter", x=x, y=b, marker_color=SER_B, marker_line_width=0, hovertext=hb,
                        hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
            fig.add_bar(name="Latest quarter", x=x, y=a, marker_color=SER_A, marker_line_width=0, hovertext=ha,
                        hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
            st.plotly_chart(plot_layout(fig, "Income statement · latest quarter, $B"),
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
            fig.add_bar(name="One year earlier", x=x, y=b, marker_color=SER_B, marker_line_width=0, hovertext=hb,
                        hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
            fig.add_bar(name=f"As of {asof}", x=x, y=a, marker_color=SER_A, marker_line_width=0, hovertext=ha,
                        hovertemplate="%{x}<br>%{hovertext}<extra></extra>")
            st.plotly_chart(plot_layout(fig, f"Balance sheet · {'10-Q' if bs_new.startswith('q') else '10-K'}, $B"),
                            width="stretch", config={"displayModeBar": False})
        else:
            st.markdown("<div class='card'>Balance sheet: not found in XBRL facts.</div>", unsafe_allow_html=True)


# ----------------------------------------------------------------- tabs
if check_result == "FAIL":
    fails = re.findall(r"^- (\[.*)$", (check_md or "").split("## Warnings")[0], re.M)
    st.error("check.py found untraceable items for this company:\n\n" + "\n".join(f"- {f}" for f in fails))


B = sections(brief_md)

if section == SECTIONS[0]:
    render_charts()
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
        st.markdown("#### Fiscal year and earnings release")
        takes = []
        for metric, role, ptype, what in (("Revenue", "annual_latest", "fiscal year", "Fiscal-year revenue"),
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

if section == SECTIONS[1]:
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

if section == SECTIONS[2]:
    if not risk:
        st.info("Risk-factor comparison not available: Item 1A could not be located in both the latest and "
                "the prior 10-K.")
    else:
        items = risk["items"]
        cnt = {k: sum(1 for i in items if i["change"] == k) for k in ("new", "reworded", "restructured", "removed")}
        st.markdown(
            f"<span class='pill'><b style='color:{TEXT}'>{cnt['new']}</b><span>New</span></span>"
            f"<span class='pill'><b style='color:{STONE}'>{cnt['reworded']}</b><span>Reworded</span></span>"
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


# ----------------------------------------------------------------- catalysts tab
def level_color(score):
    if score is None:
        return MUTED
    return TEXT if score >= 8 else (STONE if score >= 5 else FAINT)  # loudest = brightest, never hue alone


def meter(score):
    c = level_color(score)
    return "<span class='meter'>" + "".join(
        f"<i style='background:{c}'></i>" if score is not None and i < score else "<i></i>"
        for i in range(10)) + "</span>"


def cat_cite(x):
    """One [C#] badge per card; the popover lists every filing item behind the quote."""
    parts = []
    for y in [x] + x.get("also", []):
        where = f"8-K Item {y['item']}" if x["source"] == "8-K" else "10-K Item 1A"
        parts.append("<br>".join([
            f"<b>{esc(where)} · {esc(y['form'])} filed {esc(y['filing_date'])}</b>",
            f"Accession {esc(y['accession'])} · {esc(y['snippet_location'])}",
            f"Rule: {esc(y['score_rule'])} → {esc(y['score'])} / 10",
            "URL: " + sec_link(y["url"])]))
    return f'<details class="cite"><summary>{esc(x["id"])}</summary><div>{"<br><br>".join(parts)}</div></details>'


if section == SECTIONS[3]:
    if not catalysts:
        st.info("Catalyst scan not available for this company yet.")
    else:
        sigs = catalysts["signals"]
        comp = catalysts["composite_score"]
        st.markdown(
            f"<div class='comp'><div><div class='lbl'>Composite catalyst score</div>"
            f"<div class='big' style='color:{level_color(comp)}'>{comp}<small> / 10</small></div></div>"
            f"<div>{meter(comp)}<div class='sub'>Highest single signal score from the last 5 8-Ks and the "
            "latest 10-K Item 1A.</div></div></div>", unsafe_allow_html=True)
        if catalysts["eightk_signal_count"] == 0:
            st.markdown("<div class='card routine'>No material 8-K governance, M&amp;A, or debt catalysts in the "
                        "last 5 filings — Routine Coverage Mode.</div>", unsafe_allow_html=True)
        for x in sigs:
            score = f"{x['score']}<small> / 10</small>" if x["score"] is not None else "<small>not scored</small>"
            quote = esc(x["snippet"]) if x["snippet"] != NOT_FOUND else f"<span style='color:{MUTED}'>Quote not found</span>"
            actions = "".join(f"<li>{esc(a)}</li>" for a in x["playbook"]["actions"])
            st.markdown(
                f"<div class='cat' style='--lvl:{level_color(x['score'])}'>"
                f"<div class='hd'><div class='ev'>{esc(x['event_type'])}</div><div class='sc'>{score}</div></div>"
                f"<div class='dt'>{esc(x['form'])} filed <span class='mono'>{esc(x['filing_date'])}</span></div>"
                f"<div class='q'>{quote} {cat_cite(x)}</div>"
                f"<div class='play'><div class='g'>Follow-up · {esc(x['playbook']['group'])}</div><ul>{actions}</ul></div></div>",
                unsafe_allow_html=True)
        with st.expander("Scanned 8-Ks and scoring rules"):
            st.dataframe(pd.DataFrame(catalysts["scanned_8ks"])[["filing_date", "form", "items", "accession", "url"]],
                         hide_index=True, width="stretch",
                         column_config={"url": st.column_config.LinkColumn("Filing", display_text="open 8-K ↗")})
            R = catalysts["rules"]
            lines = [f"Item {k}: {esc(v['event_type'])} → {esc(v['score'])}" for k, v in R["items"].items()]
            lines += [f"Item 5.02 · {esc(r['subtype'])} → {r['score']}: {esc(r['rule'])}" for r in R["item_5_02"]]
            lines += ["Item 5.02 title of a subsidiary / spin-off / other entity: 8 → 5, 5 → 3",
                      f"Item 4.01: dismissal / resignation / declined re-election / disagreement → "
                      f"{R['item_4_01']['severe']}; otherwise → {R['item_4_01']['routine']}",
                      f"Item 1A surge: {R['risk_surge']['min_new_paragraphs']}+ paragraphs labelled new, word overlap "
                      f"&lt; {R['risk_surge']['max_overlap']} with every prior paragraph, "
                      f"{R['risk_surge']['min_words']}+ words → {R['risk_surge']['score']}"]
            lines.append("Same-date signals with the same or nearly the same quote are merged into one card. "
                         "Follow-ups are research templates; nothing here is a rating, view or prediction.")
            if catalysts.get("risk_surge_note"):
                lines.append(f"This company: {esc(catalysts['risk_surge_note'])}.")
            st.markdown("<div class='card rules'>" + "<br>".join(lines) + "</div>", unsafe_allow_html=True)
