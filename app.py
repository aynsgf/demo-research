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

# LUMEN palette: obsidian canvas, rose-to-lavender light, glass surfaces.
BG, CARD, BORDER, TEXT = "#07070B", "rgba(255,255,255,0.03)", "rgba(255,255,255,0.08)", "#F9FAFB"
MUTED, ACCENT, POS, NEG, AMBER, SLATE = "#A1A1AA", "#F472B6", "#34D399", "#FB7185", "#FBBF24", "#A78BFA"
PINK_SOFT, GRID = "#F9A8D4", "rgba(255,255,255,0.06)"
SERIF = "'Instrument Serif', 'Playfair Display', Georgia, serif"
DISPLAY = "'Playfair Display', 'Instrument Serif', Georgia, serif"
SANS = "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace"
FONT_DIR = "app/static/fonts"  # served by Streamlit static serving (see config.toml)

st.set_page_config(page_title="LUMEN — SEC EDGAR Intelligence", page_icon="✦", layout="wide",
                   initial_sidebar_state="auto")


def _font_faces():
    faces = [("Playfair Display", "playfair-display", w, "normal") for w in (400, 600, 700)]
    faces += [("Playfair Display", "playfair-display", 400, "italic"),
              ("Instrument Serif", "instrument-serif", 400, "normal"),
              ("Instrument Serif", "instrument-serif", 400, "italic")]
    faces += [("Plus Jakarta Sans", "plus-jakarta-sans", w, "normal") for w in (400, 500, 600, 700)]
    faces += [("JetBrains Mono", "jetbrains-mono", w, "normal") for w in (400, 500, 600)]
    return "\n".join(
        f"@font-face {{ font-family:'{fam}'; font-style:{sty}; font-weight:{w}; font-display:swap; "
        f"src:url('{FONT_DIR}/{slug}-latin-{w}-{sty}.woff2') format('woff2'); }}"
        for fam, slug, w, sty in faces)


GRAD = "linear-gradient(135deg, #F9A8D4 0%, #F472B6 45%, #C084FC 80%, #93C5FD 100%)"
GLOW = "radial-gradient(circle at 50% 18%, rgba(244,114,182,0.16), rgba(168,85,247,0.08) 40%, transparent 70%)"

st.markdown("<style>" + _font_faces() + f"""
  html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"] {{
      background:{BG}; color:{TEXT}; font-family:{SANS}; }}
  [data-testid="stAppViewContainer"] {{ background:{GLOW}, {BG}; background-attachment:fixed; }}
  [data-testid="stHeader"] {{ background:transparent; }}
  [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {{ display:none !important; }}
  .block-container {{ padding-top:1.1rem; padding-bottom:4rem; max-width:1480px; }}
  p, li, label, span, div {{ font-family:{SANS}; }}
  h1, h2, h3, h4, h5 {{ font-family:{DISPLAY} !important; color:#FFFFFF; letter-spacing:-0.02em; }}
  h1 *, h2 *, h3 *, h4 *, h5 * {{ font-family:inherit !important; }}
  [data-testid="stMarkdownContainer"] h4 {{ font-size:1.25rem; font-weight:600; margin:.4rem 0 .6rem; }}
  [data-testid="stMarkdownContainer"] h5 {{ font-size:1.05rem; font-weight:600; color:{PINK_SOFT}; margin-top:1.1rem; }}
  code, pre {{ font-family:{MONO} !important; }}
  a {{ color:{PINK_SOFT}; text-decoration:none; border-bottom:1px solid rgba(249,168,212,.35); }}
  a:hover {{ color:#FFFFFF; border-bottom-color:#FFFFFF; }}
  .mono {{ font-family:{MONO}; font-variant-numeric:tabular-nums; }}

  /* ---------- glass primitives ---------- */
  .glass {{ background:{CARD}; backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px);
      border:1px solid {BORDER}; }}

  /* ---------- floating pill navbar ---------- */
  .nav {{ display:flex; align-items:center; justify-content:space-between; gap:14px; flex-wrap:wrap;
      background:rgba(255,255,255,0.035); backdrop-filter:blur(18px); -webkit-backdrop-filter:blur(18px);
      border:1px solid {BORDER}; border-radius:999px; padding:9px 10px 9px 14px; margin:2px 0 8px;
      box-shadow:0 10px 40px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.05); }}
  .brand {{ display:flex; align-items:center; gap:10px; }}
  .brand svg {{ width:30px; height:30px; flex:none; }}
  .brand b {{ font-family:{SANS}; font-weight:700; letter-spacing:.32em; font-size:.92rem; color:#FFFFFF; }}
  .nav .mid {{ display:flex; gap:6px; flex-wrap:wrap; justify-content:center; }}
  .nav .mid span {{ font-size:.74rem; color:{MUTED}; padding:5px 12px; border-radius:999px;
      border:1px solid rgba(255,255,255,.06); background:rgba(255,255,255,.02); white-space:nowrap; }}
  .nav .mid span b {{ color:#FFFFFF; font-weight:600; font-family:{MONO}; font-size:.72rem; }}
  .pill-badge {{ font-size:.76rem; font-weight:700; border-radius:999px; padding:8px 15px; white-space:nowrap;
      font-family:{SANS}; letter-spacing:.01em; }}
  .pill-badge.pass {{ color:#1A0B14; background:linear-gradient(135deg, #FFFFFF 0%, #FCE7F3 35%, #F9A8D4 100%);
      box-shadow:0 0 22px rgba(244,114,182,.45); }}
  .pill-badge.fail {{ color:{NEG}; background:rgba(251,113,133,.12); border:1px solid rgba(251,113,133,.5); }}
  .badge {{ font-family:{MONO}; font-size:.74rem; font-weight:600; border-radius:999px; padding:5px 12px; }}
  .badge.pass {{ color:#1A0B14; background:linear-gradient(135deg, #FFFFFF, #F9A8D4); box-shadow:0 0 18px rgba(244,114,182,.35); }}
  .badge.fail {{ color:{NEG}; background:rgba(251,113,133,.12); border:1px solid rgba(251,113,133,.5); }}
  .pill-badge.none {{ color:{MUTED}; background:rgba(255,255,255,.04); border:1px solid {BORDER}; }}

  /* ---------- editorial hero ---------- */
  .hero {{ position:relative; height:420px; margin:6px 0 26px; border-radius:28px; overflow:hidden;
      border:1px solid rgba(255,255,255,.05);
      background:radial-gradient(ellipse at 50% 42%, rgba(244,114,182,.13), rgba(168,85,247,.06) 38%, transparent 68%); }}
  .hero svg.lines {{ position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }}
  .hero .beam {{ position:absolute; left:50%; top:46px; transform:translateX(-50%); width:118px; height:300px;
      border-radius:999px; background:{GRAD}; opacity:.92;
      box-shadow:0 0 80px rgba(244,114,182,.55), 0 0 160px rgba(192,132,252,.35); }}
  .hero .beam::after {{ content:""; position:absolute; inset:0; border-radius:999px;
      background:linear-gradient(180deg, rgba(255,255,255,.55), transparent 40%, rgba(7,7,11,.25)); }}
  .hero .spark {{ position:absolute; left:50%; top:66px; transform:translateX(-50%); z-index:3;
      font-size:28px; color:#FFFFFF; text-shadow:0 0 18px #FFFFFF, 0 0 34px rgba(244,114,182,.9); }}
  .hero .title {{ position:absolute; left:0; right:0; top:150px; z-index:4; text-align:center; margin:0;
      font-family:{SERIF}; font-weight:400; color:#FFFFFF; font-size:clamp(2.6rem, 6.2vw, 5.4rem);
      line-height:.92; letter-spacing:-0.035em; text-transform:uppercase;
      text-shadow:0 6px 40px rgba(7,7,11,.65); }}
  .hero .title em {{ font-style:italic; text-transform:none; letter-spacing:-0.02em; }}
  .hero .sub {{ position:absolute; left:0; right:0; top:352px; z-index:4; text-align:center; color:#E4E4E7;
      font-size:.95rem; letter-spacing:.04em; }}
  .hero .sub b {{ font-family:{MONO}; color:#FFFFFF; font-weight:500; }}
  /* ---------- catalysts & playbook (glass) ---------- */
  .comp {{ display:flex; align-items:center; gap:22px; flex-wrap:wrap; background:{CARD};
      backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px); border:1px solid {BORDER};
      border-radius:18px; padding:16px 20px; margin:8px 0 16px; position:relative; overflow:hidden; }}
  .comp::before {{ content:""; position:absolute; left:0; right:0; top:0; height:2px; background:{GRAD}; }}
  .comp .big {{ font-family:{MONO}; font-size:2.4rem; font-weight:600; line-height:1; font-variant-numeric:tabular-nums; }}
  .comp .big small {{ font-size:.95rem; color:{MUTED}; }}
  .comp .lbl {{ color:{MUTED}; font-size:.68rem; text-transform:uppercase; letter-spacing:.16em; font-weight:600; }}
  .comp .sub {{ color:{MUTED}; font-size:.74rem; }}
  .meter {{ display:inline-flex; gap:3px; vertical-align:middle; }}
  .meter i {{ display:inline-block; width:10px; height:14px; border-radius:3px; background:rgba(255,255,255,.07); }}
  .cat {{ background:{CARD}; backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px); border:1px solid {BORDER};
      border-radius:18px; margin-bottom:14px; overflow:hidden; transition:border-color .25s, box-shadow .25s; }}
  .cat:hover {{ border-color:rgba(244,114,182,.35); box-shadow:0 0 30px rgba(244,114,182,.12); }}
  .cat .hd {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; padding:12px 16px;
      border-bottom:1px solid rgba(255,255,255,.06); font-size:.8rem; }}
  .cat .hd .ev {{ font-family:{DISPLAY}; font-size:1.05rem; font-weight:600; color:#FFFFFF; }}
  .cat .hd .it {{ font-family:{MONO}; font-size:.64rem; font-weight:600; letter-spacing:.06em; border-radius:999px;
      padding:2px 10px; color:#1A0B14; }}
  .cat .hd .dt {{ color:{MUTED}; font-size:.74rem; }}
  .cat .hd .sc {{ margin-left:auto; display:flex; align-items:center; gap:8px; font-family:{MONO}; font-weight:600; }}
  .cat .q {{ position:relative; margin:14px 16px 8px; padding:2px 0 2px 16px; font-family:{SERIF};
      font-size:1.08rem; line-height:1.55; color:#F4F4F5; }}
  .cat .q::before {{ content:""; position:absolute; left:0; top:4px; bottom:4px; width:2px; border-radius:2px; background:{GRAD}; }}
  .cat .loc {{ color:{MUTED}; font-size:.7rem; margin:0 16px 12px; font-family:{MONO}; }}
  .play {{ margin:0 16px 16px; border-radius:14px; padding:12px 14px; background:rgba(244,114,182,.06);
      border:1px solid rgba(244,114,182,.22); font-size:.84rem; }}
  .play .t {{ color:{PINK_SOFT}; font-size:.66rem; text-transform:uppercase; letter-spacing:.16em; font-weight:700; }}
  .play .g {{ color:#FFFFFF; font-weight:600; margin:4px 0 4px; }}
  .play ol {{ margin:2px 0 0 18px; padding:0; }} .play li {{ margin:2px 0; line-height:1.5; }}
  .play .tmpl {{ color:{MUTED}; font-size:.68rem; margin-top:6px; }}

  @media (max-width: 900px) {{
    .cat .hd .sc {{ margin-left:0; width:100%; }}
    .nav {{ border-radius:22px; padding:12px; }}
    .nav .mid {{ justify-content:flex-start; }}
    .pill-badge {{ width:100%; text-align:center; }}
    .co-head .tk {{ font-size:2.1rem; }} .co-head .nm {{ font-size:1.2rem; }}
    .hero {{ height:auto; padding:34px 14px 18px; display:grid; grid-template-columns:1fr 1fr; gap:10px; }}
    .hero svg.lines {{ display:none; }}
    .hero .beam {{ top:18px; width:84px; height:210px; }}
    .hero .spark {{ top:30px; }}
    .hero .title, .hero .sub {{ position:relative; top:auto; grid-column:1 / -1; }}
    .hero .title {{ margin-top:70px; font-size:2.5rem; word-break:keep-all; overflow-wrap:normal; }}
    .hero .sub {{ margin:12px 0 10px; font-size:.82rem; }}
  }}

  /* ---------- section label ---------- */
  .eyebrow {{ font-size:.7rem; letter-spacing:.28em; text-transform:uppercase; color:{PINK_SOFT}; margin:4px 0 2px; }}
  .co-head {{ display:flex; align-items:baseline; gap:14px; flex-wrap:wrap; margin:0 0 4px; }}
  .co-head .tk {{ font-family:{DISPLAY}; font-size:2.6rem; font-weight:700; color:#FFFFFF; letter-spacing:-0.03em; }}
  .co-head .nm {{ font-family:{SERIF}; font-style:italic; font-size:1.45rem; color:#E4E4E7; }}
  .chip {{ font-size:.72rem; color:{PINK_SOFT}; border:1px solid rgba(244,114,182,.3); border-radius:999px;
      padding:4px 11px; background:rgba(244,114,182,.07); }}
  .note {{ color:{MUTED}; font-size:.78rem; border-left:2px solid rgba(244,114,182,.5); padding:4px 12px; margin:8px 0 18px; }}

  /* ---------- KPI cards ---------- */
  .kpi {{ position:relative; background:{CARD}; backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px);
      border:1px solid {BORDER}; border-radius:18px; padding:18px 18px 16px; height:100%; overflow:hidden;
      transition:box-shadow .25s, border-color .25s; }}
  .kpi::before {{ content:""; position:absolute; left:0; right:0; top:0; height:2px; background:{GRAD}; opacity:.9; }}
  .kpi:hover {{ border-color:rgba(244,114,182,.35); box-shadow:0 0 30px rgba(244,114,182,.16); }}
  .kpi .lbl {{ color:{MUTED}; font-size:.7rem; text-transform:uppercase; letter-spacing:.16em; font-weight:600; }}
  .kpi .val {{ font-family:{MONO}; font-variant-numeric:tabular-nums; font-size:1.75rem; font-weight:600;
      color:#FFFFFF; margin:10px 0 8px; letter-spacing:-0.02em; }}
  .kpi .meta {{ color:{MUTED}; font-size:.72rem; margin-top:10px; }}
  .yoy {{ display:inline-block; font-family:{MONO}; font-variant-numeric:tabular-nums; font-size:.74rem;
      font-weight:600; border-radius:999px; padding:3px 10px; }}
  .yoy.pos {{ color:{POS}; background:rgba(52,211,153,.12); border:1px solid rgba(52,211,153,.3); }}
  .yoy.neg {{ color:{NEG}; background:rgba(251,113,133,.12); border:1px solid rgba(251,113,133,.3); }}
  .yoy.na {{ color:{MUTED}; background:rgba(255,255,255,.04); border:1px solid {BORDER}; }}

  /* ---------- panels, quotes, takeaways ---------- */
  .card {{ background:{CARD}; backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px);
      border:1px solid {BORDER}; border-radius:16px; padding:16px 18px; margin-bottom:12px; }}
  .meta-card {{ background:rgba(255,255,255,.025); border:1px solid {BORDER}; border-radius:16px;
      padding:12px 14px; font-size:.8rem; }}
  .meta-card .row {{ display:flex; justify-content:space-between; gap:8px; padding:5px 0;
      border-bottom:1px solid rgba(255,255,255,.05); }}
  .meta-card .row:last-child {{ border-bottom:none; }}
  .meta-card .k {{ color:{MUTED}; }}
  .meta-card .v {{ font-family:{MONO}; font-variant-numeric:tabular-nums; color:#FFFFFF; font-size:.76rem; }}
  .quote {{ position:relative; background:{CARD}; backdrop-filter:blur(16px); border:1px solid {BORDER};
      border-radius:16px; padding:16px 20px 16px 22px; margin-bottom:12px; font-family:{SERIF};
      font-size:1.18rem; line-height:1.5; color:#F4F4F5; }}
  .quote::before {{ content:""; position:absolute; left:0; top:14px; bottom:14px; width:2px; border-radius:2px; background:{GRAD}; }}
  .take {{ padding:10px 0; border-bottom:1px solid rgba(255,255,255,.06); line-height:1.6; font-size:.92rem; }}

  /* ---------- citation pills ---------- */
  details.cite {{ display:inline-block; margin:0 2px; vertical-align:baseline; }}
  details.cite[open] {{ display:block; margin:6px 0 10px; }}
  details.cite > summary {{ list-style:none; cursor:pointer; display:inline-block; font-family:{MONO};
      font-size:.66rem; font-weight:600; color:{PINK_SOFT}; background:rgba(244,114,182,0.15);
      border:1px solid rgba(244,114,182,.32); border-radius:999px; padding:1px 8px; backdrop-filter:blur(8px);
      transition:box-shadow .2s, background .2s; }}
  details.cite > summary:hover {{ box-shadow:0 0 14px rgba(244,114,182,.45); background:rgba(244,114,182,.24); }}
  details.cite > summary::-webkit-details-marker {{ display:none; }}
  details.cite[open] > summary {{ background:rgba(244,114,182,.3); color:#FFFFFF; }}
  details.cite > div {{ margin-top:8px; max-width:640px; background:rgba(18,14,24,.92); backdrop-filter:blur(16px);
      border:1px solid rgba(244,114,182,.35); border-radius:14px; padding:12px 14px; font-size:.78rem;
      line-height:1.5; color:{TEXT}; font-family:{SANS}; box-shadow:0 14px 40px rgba(0,0,0,.6), 0 0 24px rgba(244,114,182,.12); }}
  details.cite code {{ white-space:pre-wrap; word-break:break-all; color:#E9D5FF; background:rgba(0,0,0,.35);
      font-size:.7rem; border-radius:6px; padding:1px 4px; }}

  /* ---------- risk diffs ---------- */
  .tag {{ display:inline-block; font-family:{MONO}; font-size:.62rem; font-weight:600; letter-spacing:.1em;
      border-radius:999px; padding:2px 9px; margin-right:8px; }}
  .tag.new {{ color:#1A1203; background:linear-gradient(135deg, #FDE68A, #FBBF24 55%, #FB7185); }}
  .tag.rew {{ color:#1A0B14; background:{GRAD}; }}
  .tag.res {{ color:#EDE9FE; background:rgba(167,139,250,.22); border:1px solid rgba(167,139,250,.4); }}
  .tag.rem {{ color:#FFF1F2; background:rgba(251,113,133,.25); border:1px solid rgba(251,113,133,.55); }}
  .risk {{ background:{CARD}; backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px); border:1px solid {BORDER};
      border-radius:16px; padding:16px 18px; margin-bottom:12px; line-height:1.62; font-size:.9rem; color:#E4E4E7; }}
  .risk.new {{ border-color:rgba(251,191,36,.35); box-shadow:inset 3px 0 0 #FBBF24; }}
  .risk.rem {{ border-color:rgba(251,113,133,.35); box-shadow:inset 3px 0 0 {NEG}; }}
  .risk.rew {{ border-color:rgba(244,114,182,.35); box-shadow:inset 3px 0 0 {ACCENT}; }}
  .risk .hd {{ color:{MUTED}; font-size:.72rem; margin-bottom:8px; font-family:{MONO}; }}
  ins.add {{ text-decoration:none; color:#A7F3D0; background:rgba(52,211,153,.16); border-radius:4px; padding:0 2px; }}
  del.cut {{ color:#FECDD3; background:rgba(251,113,133,.16); border-radius:4px; padding:0 2px; }}
  mark {{ background:rgba(244,114,182,.35); color:#FFFFFF; border-radius:3px; }}
  .pill {{ display:inline-block; border:1px solid {BORDER}; border-radius:16px; padding:10px 18px; margin:0 8px 8px 0;
      background:{CARD}; backdrop-filter:blur(16px); }}
  .pill b {{ font-family:{MONO}; font-size:1.35rem; display:block; font-weight:600; }}
  .pill span {{ color:{MUTED}; font-size:.7rem; letter-spacing:.08em; text-transform:uppercase; }}

  /* ---------- sidebar ---------- */
  [data-testid="stSidebar"] {{ background:#0A0A0F; border-right:1px solid rgba(255,255,255,.06); }}
  [data-testid="stSidebar"] label p {{ font-size:.72rem; letter-spacing:.14em; text-transform:uppercase; color:{MUTED}; }}
  [data-baseweb="select"] > div {{ background:rgba(255,255,255,.03) !important; border-color:rgba(255,255,255,.1) !important;
      border-radius:14px !important; transition:border-color .2s, box-shadow .2s; }}
  [data-baseweb="select"] > div:hover {{ border-color:rgba(244,114,182,.4) !important; }}
  [data-baseweb="select"] > div:focus-within {{ border-color:{ACCENT} !important; box-shadow:0 0 0 3px rgba(244,114,182,.18) !important; }}
  [data-baseweb="popover"] li[aria-selected="true"] {{ background:rgba(244,114,182,.16) !important; }}
  [data-testid="stDownloadButton"] button, [data-testid="stBaseButton-secondary"] {{
      background:rgba(244,114,182,.07) !important; color:{PINK_SOFT} !important;
      border:1px solid rgba(244,114,182,.32) !important; border-radius:999px !important; font-weight:600 !important;
      transition:box-shadow .2s, background .2s; }}
  [data-testid="stDownloadButton"] button:hover {{ background:rgba(244,114,182,.16) !important;
      box-shadow:0 0 22px rgba(244,114,182,.35) !important; color:#FFFFFF !important; }}
  [data-testid="stTextInput"] input, [data-testid="stNumberInput"] input {{ background:rgba(255,255,255,.03) !important; }}
  [data-testid="stTextInput"] > div > div, [data-testid="stNumberInput"] > div > div {{ border-radius:12px !important; }}
  [data-baseweb="tag"] {{ background:rgba(244,114,182,.18) !important; border-radius:999px !important; }}
  [data-baseweb="tag"] span {{ color:{PINK_SOFT} !important; }}

  /* ---------- tabs ---------- */
  [data-baseweb="tab-list"] {{ gap:4px; border-bottom:1px solid rgba(255,255,255,.07); }}
  [data-baseweb="tab"] {{ background:transparent !important; border-radius:999px 999px 0 0; padding:10px 16px; }}
  [data-baseweb="tab"] p {{ font-size:.86rem; font-weight:600; color:{MUTED}; }}
  [data-baseweb="tab"][aria-selected="true"] p {{ color:#FFFFFF; }}
  [data-baseweb="tab-highlight"] {{ background:{ACCENT} !important; height:2px !important;
      box-shadow:0 0 12px {ACCENT}, 0 0 24px rgba(244,114,182,.6); }}
  [data-baseweb="tab-border"] {{ background:transparent !important; }}
  [data-testid="stExpander"] details {{ background:{CARD}; border:1px solid {BORDER} !important; border-radius:16px; }}
  [data-testid="stCheckbox"] {{ background:rgba(255,255,255,.02); border:1px solid rgba(255,255,255,.06);
      border-radius:12px; padding:8px 12px; margin-bottom:6px; transition:border-color .2s; }}
  [data-testid="stCheckbox"]:hover {{ border-color:rgba(244,114,182,.35); }}
  [data-testid="stProgress"] [role="progressbar"] > div > div {{ background:{GRAD} !important; }}
  [data-testid="stDataFrame"] {{ border:1px solid {BORDER}; border-radius:14px; overflow:hidden; }}
  [data-testid="stTable"] table, [data-testid="stMarkdownContainer"] table {{ font-size:.8rem; }}
  [data-testid="stMarkdownContainer"] table td, [data-testid="stMarkdownContainer"] table th {{
      border-color:rgba(255,255,255,.08) !important; font-family:{MONO}; font-size:.74rem; }}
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


# Geometric monogram: a four-point star inside a rose-to-lavender ring.
MONOGRAM = """<svg viewBox="0 0 32 32" aria-hidden="true"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#F9A8D4"/><stop offset=".45" stop-color="#F472B6"/><stop offset=".8" stop-color="#C084FC"/>
<stop offset="1" stop-color="#93C5FD"/></linearGradient></defs>
<circle cx="16" cy="16" r="14.5" fill="none" stroke="url(#lg)" stroke-width="1.4"/>
<path d="M16 5.5 L18.3 13.7 L26.5 16 L18.3 18.3 L16 26.5 L13.7 18.3 L5.5 16 L13.7 13.7 Z" fill="url(#lg)"/></svg>"""

# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"<div class='brand' style='margin:2px 0 4px'>{MONOGRAM}<b>LUMEN</b></div>"
                f"<div style='color:{MUTED};font-size:0.74rem;margin-bottom:16px'>SEC EDGAR Intelligence · "
                f"{len(tickers)} US large caps</div>", unsafe_allow_html=True)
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

# ----------------------------------------------------------------- navbar
if check_result == "PASS":
    badge = "<span class='pill-badge pass' title='Every number, date, quote and snippet traced to its SEC source'>Source-traced · check.py PASS ↗</span>"
elif check_result == "FAIL":
    badge = "<span class='pill-badge fail'>check.py FAIL</span>"
else:
    badge = "<span class='pill-badge none'>Not yet generated</span>"
st.markdown(f"""
<div class="nav">
  <div class="brand">{MONOGRAM}<b>LUMEN</b></div>
  <div class="mid"><span><b>{esc(ticker)}</b> · {esc(entry.get('sector', ''))}</span></div>
  {badge}
</div>""", unsafe_allow_html=True)

# ----------------------------------------------------------------- hero
st.markdown(f"""
<div class="hero">
  <svg class="lines" viewBox="0 0 1200 420" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="hl" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#F9A8D4" stop-opacity=".05"/><stop offset=".5" stop-color="#F472B6" stop-opacity=".55"/>
      <stop offset="1" stop-color="#C084FC" stop-opacity=".05"/></linearGradient></defs>
    <g fill="none" stroke="url(#hl)" stroke-width="1" vector-effect="non-scaling-stroke">
      <ellipse cx="600" cy="230" rx="430" ry="170" stroke-opacity=".35" vector-effect="non-scaling-stroke"/>
    </g>
  </svg>
  <div class="beam"></div><div class="spark">✦</div>
  <div class="title" role="heading" aria-level="1">SEC EDGAR<br><em>Intelligence</em></div>
  <div class="sub">Tracking <b>{len(tickers)}</b> Enterprise Leaders · Automated Weekday Research</div>
</div>
""", unsafe_allow_html=True)

if not manifest or not rows:
    st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span></div>", unsafe_allow_html=True)
    st.info(f"No output for {ticker} yet. It is generated by the daily run "
            f"(`python3 run_all.py --all`)." + (f" Last error: {entry['error']}" if entry.get("error") else ""))
    st.stop()

st.markdown(f"<div class='co-head'><span class='tk'>{esc(ticker)}</span><span class='nm'>{esc(manifest['company'])}</span>"
            f"<span class='chip'>{esc(entry.get('sector', ''))}</span><span class='chip mono'>CIK {esc(manifest.get('cik', ''))}</span></div>", unsafe_allow_html=True)
st.markdown("<div class='note'>Automated from SEC filings · 10-Q and release figures unaudited · not investment advice · "
            "tap any <b>R#</b> / <b>S#</b> badge for its source</div>", unsafe_allow_html=True)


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
        title=dict(text=title, font=dict(size=17, color="#FFFFFF", family="Playfair Display, Georgia, serif"), x=0.01),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT, family="Plus Jakarta Sans, -apple-system, Segoe UI, sans-serif", size=12),
        barmode="group", bargap=0.32, bargroupgap=0.1, height=380, barcornerradius=6,
        margin=dict(l=10, r=10, t=44, b=56),
        legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="center", x=0.5, bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(gridcolor=GRID, zerolinecolor=GRID, tickprefix="$", ticksuffix="B", tickformat=",.0f",
                   tickfont=dict(family="JetBrains Mono, monospace", size=11, color="#D4D4D8")),
        xaxis=dict(gridcolor="rgba(0,0,0,0)", tickangle=0, tickfont=dict(color="#F9FAFB", size=12)),
        hoverlabel=dict(bgcolor="#140F1C", bordercolor=ACCENT,
                        font=dict(color=TEXT, family="JetBrains Mono, monospace", size=11)))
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


c1, c2 = st.columns([1.15, 1])
with c1:
    x, a, b, ha, hb = bars([("Revenue", "Revenue"), ("Operating income", "Operating income"),
                            ("Net income", "Net income")], "quarterly_latest", "quarterly_prior_year", "quarter")
    if x:
        fig = go.Figure()
        fig.add_bar(name="Prior-year quarter", x=x, y=b, marker_color=SLATE, marker_line_width=0, hovertext=hb,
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
        fig.add_bar(name="One year earlier", x=x, y=b, marker_color=SLATE, marker_line_width=0, hovertext=hb,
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

t1, t2, t3, t4 = st.tabs(["Executive Brief", "Financials & Audit Trail", "Item 1A Risk Diffs",
                          "IB Catalysts & Playbook"])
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


# ----------------------------------------------------------------- catalysts tab
def level_color(score):
    if score is None:
        return MUTED
    return NEG if score >= 8 else (AMBER if score >= 5 else POS)  # rose / amber / emerald


def meter(score):
    c = level_color(score)
    return "<span class='meter'>" + "".join(
        f"<i style='background:{c}'></i>" if score is not None and i < score else "<i></i>"
        for i in range(10)) + "</span>"


def cat_cite(x):
    body = "<br>".join([
        f"<b>{esc(x['id'])} · {esc(x['form'])} filed {esc(x['filing_date'])}</b>",
        f"Accession {esc(x['accession'])}"
        + (f" · items listed by EDGAR: {esc(x['items_listed'])}" if x.get("items_listed") else ""),
        f"Evidence location: {esc(x['snippet_location'])}",
        f"Score rule: {esc(x['score_rule'])}",
        "URL: " + sec_link(x["url"]),
        f"Cached copy: <code>{esc(x.get('cache_file', ''))}</code> (check.py confirms the quote is in it)"])
    return f'<details class="cite"><summary>{esc(x["id"])}</summary><div>{body}</div></details>'


with t4:
    if not catalysts:
        st.info("Catalyst scan not available for this company yet. It is generated by the daily run.")
    else:
        sigs = catalysts["signals"]
        comp = catalysts["composite_score"]
        n8k = catalysts["eightk_signal_count"]
        st.markdown(
            f"<div class='comp'><div><div class='lbl'>Composite catalyst risk score</div>"
            f"<div class='big' style='color:{level_color(comp)}'>{comp}<small> /10</small></div></div>"
            f"<div>{meter(comp)}<div class='sub' style='margin-top:6px'>Highest score among {len(sigs)} signal(s) · "
            f"{n8k} from the last {len(catalysts['scanned_8ks'])} 8-Ks · rule-based triage, not a rating or prediction</div></div></div>",
            unsafe_allow_html=True)
        if n8k == 0:
            st.markdown("<div class='card' style='border-color:rgba(52,211,153,.35);box-shadow:inset 3px 0 0 " + POS + "'>"
                        "<b style='color:" + POS + "'>No material 8-K governance, M&amp;A, or debt catalysts in the last 5 "
                        "filings — Routine Coverage Mode.</b></div>", unsafe_allow_html=True)
        for x in sigs:
            badge = f"8-K ITEM {x['item']}" if x["source"] == "8-K" else "10-K ITEM 1A"
            col = level_color(x["score"])
            score_txt = f"{x['score']}/10" if x["score"] is not None else "not scored"
            extra = (f" · {x['new_paragraphs']} paragraphs labelled new" if x.get("new_paragraphs") else "")
            quote = esc(x["snippet"]) if x["snippet"] != NOT_FOUND else f"<span style='color:{MUTED}'>Quote: not found</span>"
            actions = "".join(f"<li>{esc(a)}</li>" for a in x["playbook"]["actions"])
            st.markdown(
                f"<div class='cat'><div class='hd'><span class='it' style='background:{col}'>{esc(badge)}</span>"
                f"<span class='ev'>{esc(x['event_type'])}</span><span class='dt'>{esc(x['form'])} filed "
                f"{esc(x['filing_date'])}{esc(extra)}</span>"
                f"<span class='sc' style='color:{col}'>{meter(x['score'])} {esc(score_txt)}</span></div>"
                f"<div class='q'>{quote} {cat_cite(x)}</div>"
                f"<div class='loc'>{esc(x['snippet_location'])} · {esc(x['score_rule'])}</div>"
                f"<div class='play'><div class='t'>Recommended IB coverage action</div>"
                f"<div class='g'>{esc(x['playbook']['group'])}</div><ol>{actions}</ol>"
                f"<div class='tmpl'>Fixed playbook template for this event type, not derived from the filing.</div></div></div>",
                unsafe_allow_html=True)
        if catalysts.get("risk_surge_note"):
            st.caption(f"Item 1A surge check: {catalysts['risk_surge_note']}.")
        with st.expander("Scanned 8-Ks and scoring rules"):
            st.dataframe(pd.DataFrame(catalysts["scanned_8ks"])[["filing_date", "form", "items", "accession", "url"]],
                         hide_index=True, width="stretch",
                         column_config={"url": st.column_config.LinkColumn("Filing", display_text="open 8-K ↗")})
            st.markdown("<div class='card'>" + "<br>".join(
                [f"Item {k}: {esc(v['event_type'])} → {esc(v['score'])}" for k, v in catalysts["rules"]["items"].items()]
                + [f"Item 5.02 · {esc(r['subtype'])} → {r['score']}: {esc(r['rule'])}" for r in catalysts["rules"]["item_5_02"]]
                + [f"Item 1A surge: ≥{catalysts['rules']['risk_surge']['min_new_paragraphs']} new paragraphs → "
                   f"{catalysts['rules']['risk_surge']['score']}", esc(catalysts["disclaimer"])]) + "</div>",
                unsafe_allow_html=True)

