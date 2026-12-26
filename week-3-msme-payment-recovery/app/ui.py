"""DuesPilot design system.

Principles: neutral greys + one brand teal; colour only carries meaning (amber = needs you, red = overdue/problem,
green = paid); one monochrome icon set (Material Symbols); one type scale with aligned figures; calm surfaces.
"""
from __future__ import annotations

import html
import re
from datetime import date

import streamlit as st

from duespilot import config as C
from duespilot import store
from duespilot.money import inr

# ---------- tokens ----------
BRAND, BRAND_50 = "#0F766E", "var(--brand-50)"
INK, MUTED, LINE = "var(--ink)", "var(--muted)", "var(--line)"
NEUTRAL = ("var(--body)", "var(--subtle)", "var(--faint)")     # text, background, dot
AMBER = ("var(--amber)", "var(--amber-bg)", "#F79009")         # needs you
RED = ("var(--red)", "var(--red-bg)", "#F04438")               # overdue / problem / legal
GREEN = ("var(--green)", "var(--green-bg)", "#12B76A")         # paid / passed
TEAL = ("var(--brand-fg)", "var(--brand-50)", "#14B8A6")       # brand / AI

STEP_META = {  # step -> (label, text colour, background): only legal steps get a colour
    0: ("No step yet", NEUTRAL[0], NEUTRAL[1]), 1: ("Friendly reminder", NEUTRAL[0], NEUTRAL[1]),
    2: ("Firm reminder", NEUTRAL[0], NEUTRAL[1]), 3: ("Tax-deduction note", NEUTRAL[0], NEUTRAL[1]),
    4: ("Legal notice", RED[0], RED[1]), 5: ("ODR filing pack", RED[0], RED[1]),
}
QUEUE_META = {  # status -> (label, material icon, text colour, background, next step, dot colour)
    "with_advocate": ("With advocate", "gavel", AMBER[0], AMBER[1], "Next: advocate signs", AMBER[2]),
    "sent": ("Awaiting reply", "schedule_send", NEUTRAL[0], NEUTRAL[1], "Next: log their reply", NEUTRAL[2]),
    "promised": ("Promised", "event", NEUTRAL[0], NEUTRAL[1], "Next: collect on date", NEUTRAL[2]),
    "disputed": ("Disputed", "report", RED[0], RED[1], "Next: resolve it", RED[2]),
    "ready_to_file": ("ODR · to file", "account_balance", AMBER[0], AMBER[1], "Next: file online", AMBER[2]),
    "filed": ("ODR · filed", "account_balance", NEUTRAL[0], NEUTRAL[1], "With the council", NEUTRAL[2]),
    "closed": ("Paid", "check_circle", GREEN[0], GREEN[1], "Done", GREEN[2]),
}
STATUS_STYLE = {
    "overdue": ("Overdue", RED[1], RED[0]), "paid_late": ("Paid late · interest due", AMBER[1], AMBER[0]),
    "not_due": ("Not yet due", NEUTRAL[1], NEUTRAL[0]), "paid_on_time": ("Paid on time", GREEN[1], GREEN[0]),
    "disputed": ("Disputed", RED[1], RED[0]),
}
COVERAGE_STYLE = {
    "covered": ("Protected by MSMED Act", GREEN[1], GREEN[0]),
    "not_covered_medium": ("Not covered · medium", NEUTRAL[1], NEUTRAL[0]),
    "not_covered_trader": ("Not covered · trader", NEUTRAL[1], NEUTRAL[0]),
    "not_covered_pre_registration": ("Not covered · before Udyam", NEUTRAL[1], NEUTRAL[0]),
}
# legacy emoji arguments -> monochrome icons
MS = {"⏳": "schedule", "📈": "trending_up", "💰": "payments", "📨": "send", "🔔": "notifications", "🧾": "receipt_long",
      "🏢": "apartment", "🛡️": "verified_user", "🗓️": "event", "📘": "menu_book", "🏦": "account_balance", "✨": "auto_awesome",
      "⚖️": "gavel", "🏛️": "account_balance", "📕": "picture_as_pdf", "🌐": "language", "⚠️": "report", "📭": "inbox",
      "📁": "folder", "🎉": "task_alt", "🗂️": "view_kanban", "📝": "edit_note", "⏸️": "pause_circle", "✔️": "check_circle"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root { --brand:#0F766E; --brand-600:#115E59; --brand-50:#F0FDFA; --brand-fg:#0F766E; --brand-line:#99F6E4; --ink:#101828; --body:#344054; --body-2:#475467;
  --muted:#667085; --faint:#98A2B3; --line:#EAECF0; --line-2:#E4E7EC; --line-3:#D0D5DD; --bg:#F8F9FB; --surface:#FFFFFF; --surface-2:#F9FAFB; --subtle:#F2F4F7;
  --glass:rgba(255,255,255,.92); --amber:#B54708; --amber-bg:#FFFAEB; --amber-line:#FEDF89; --red:#B42318; --red-bg:#FEF3F2; --red-line:#FECDCA;
  --green:#067647; --green-bg:#ECFDF3; --green-line:#ABEFC6; }
html, body, [class*="css"], .stApp, button, input, textarea { font-family:"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
.stApp { background:var(--bg); }
#MainMenu, footer, [data-testid="stStatusWidget"], [data-testid="stDecoration"] {visibility:hidden;}
.block-container {padding-top:3.6rem; padding-bottom:3rem; max-width:1320px;}
h1,h2,h3,h4 {letter-spacing:-.02em; color:var(--ink); font-weight:700;}
.msi {font-family:'Material Symbols Rounded'; font-weight:400; font-style:normal; font-size:20px; line-height:1; letter-spacing:normal;
  text-transform:none; display:inline-block; white-space:nowrap; direction:ltr; -webkit-font-smoothing:antialiased; vertical-align:middle;
  font-variation-settings:'FILL' 0, 'wght' 400, 'GRAD' 0, 'opsz' 20;}
.num, .dp-kpi .val, .dp-tile .a, [data-testid="stDataFrame"] {font-variant-numeric:tabular-nums;}

/* ===== top bar ===== */
header[data-testid="stHeader"] {height:60px; background:var(--glass) !important; backdrop-filter:blur(12px); border-bottom:1px solid var(--line);}
[data-testid="stHeaderLogo"] {height:28px !important;}
[data-testid="stTopNav"] {gap:2px;}
[data-testid="stTopNavLink"] {padding:7px 13px !important; border-radius:8px !important; background:transparent !important; color:var(--body-2) !important;
  transition:background .15s ease, color .15s ease; position:relative;}
[data-testid="stTopNavLink"]:hover {background:var(--subtle) !important; color:var(--ink) !important;}
[data-testid="stTopNavLink"] p, [data-testid="stTopNavLink"] span {font-weight:600 !important; font-size:.88rem !important;}
[data-testid="stTopNavLink"] [data-testid="stIconMaterial"] {color:var(--faint) !important; font-size:1.1rem !important;}
[class*="st-key-dp-bell"] {position:fixed !important; top:11px; right:24px; z-index:1000003; width:auto !important;}
.st-key-dp-theme {position:fixed !important; top:11px; right:118px; z-index:1000003; width:auto !important;}
.st-key-dp-theme button {height:38px; min-height:38px; width:40px; padding:0 !important; border-radius:10px !important;}
[class*="st-key-dp-bell"] [data-testid="stPopoverButton"] {height:38px; min-height:38px; border-radius:10px !important; padding:0 12px !important;}

.dp-nt-h {font-weight:700; font-size:.95rem; color:var(--ink); display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; min-width:360px;}
.dp-nt-h span {font-size:.72rem; font-weight:600; color:var(--amber); background:var(--amber-bg); border:1px solid var(--amber-line); border-radius:99px; padding:1px 9px;}
.dp-nt {display:flex; gap:10px; align-items:flex-start; padding:10px 0 0; border-top:1px solid var(--line); margin-top:6px;}
.dp-nt .ic {width:30px; height:30px; border-radius:8px; display:flex; align-items:center; justify-content:center; flex:none; background:var(--subtle); color:var(--body-2);}
.dp-nt .ic.urgent {background:var(--amber-bg); color:var(--amber);}
.dp-nt .t {font-weight:600; font-size:.85rem; color:var(--ink);} .dp-nt .s {font-size:.76rem; color:var(--muted); margin-top:1px;}
.dp-me {position:fixed; top:13px; right:22px; z-index:1000002;}
.dp-me .who {display:flex; align-items:center; gap:9px; background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:3px 12px 3px 4px; height:38px;}
.dp-me .who .n {font-size:.8rem; font-weight:600; color:var(--ink); line-height:1.15;} .dp-me .who .c {font-size:.7rem; color:var(--muted);}

/* ===== left navigation ===== */
section[data-testid="stSidebar"] {background:var(--surface) !important; border-right:1px solid var(--line); width:252px !important; min-width:252px !important;}
section[data-testid="stSidebar"] > div {padding-top:6px;}
[data-testid="stSidebarHeader"] {padding:18px 20px 10px !important;}
[data-testid="stSidebarNav"] {padding:4px 12px 0 !important;}
[data-testid="stNavSectionHeader"], [data-testid="stSidebarNav"] header {font-size:.68rem !important; font-weight:700 !important; letter-spacing:.09em;
  text-transform:uppercase; color:var(--faint) !important; padding:14px 10px 6px !important;}
[data-testid="stNavSectionHeader"] * {color:var(--faint) !important; font-size:.68rem !important; font-weight:700 !important;}
[data-testid="stSidebarNavLink"] {position:relative; border-radius:8px !important; padding:7px 10px !important; margin:1px 0 !important; transition:background .12s ease;}
[data-testid="stSidebarNavLink"]:hover {background:var(--subtle) !important;}
[data-testid="stSidebarNavLink"] span, [data-testid="stSidebarNavLink"] p {font-size:.89rem !important; font-weight:500 !important; color:var(--body) !important;}
[data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] {color:var(--faint) !important; font-size:1.15rem !important;}
[data-testid="stSidebarNavSeparator"] {display:none;}
.dp-side-me {position:fixed; bottom:16px; left:12px; width:228px; display:flex; gap:10px; align-items:center; padding:10px 12px; border:1px solid var(--line);
  border-radius:12px; background:var(--surface-2);}
.dp-side-me .n {font-size:.84rem; font-weight:600; color:var(--ink); line-height:1.2;} .dp-side-me .c {font-size:.7rem; color:var(--muted); line-height:1.3;}
[data-testid="stSidebarCollapseButton"], [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {display:none !important;}
/* the navigation is always visible: never let a rerun collapse it */
section[data-testid="stSidebar"], section[data-testid="stSidebar"][aria-expanded="false"] {transform:none !important; margin-left:0 !important;
  left:0 !important; visibility:visible !important; position:relative !important;}
[data-testid="stAppViewContainer"] {overflow-x:hidden !important;}

/* ===== buttons ===== */
[data-testid="stBaseButton-primary"] {background:var(--brand) !important; border:1px solid var(--brand) !important; color:#fff !important;
  border-radius:10px !important; font-weight:600 !important; box-shadow:0 1px 2px rgba(16,24,40,.08); transition:background .12s ease;}
[data-testid="stBaseButton-primary"]:hover {background:var(--brand-600) !important; border-color:var(--brand-600) !important;}
[data-testid="stBaseButton-primary"] p, [data-testid="stBaseButton-primary"] span {color:#fff !important;}
[data-testid="stBaseButton-primary"]:disabled {background:var(--line-3) !important; border-color:var(--line-3) !important; box-shadow:none !important; cursor:not-allowed;}
[data-testid="stBaseButton-secondary"], [data-testid="stPopoverButton"] {border-radius:10px !important; border:1px solid var(--line-3) !important;
  background:var(--surface) !important; color:var(--body) !important; font-weight:600 !important; box-shadow:0 1px 2px rgba(16,24,40,.04);}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stPopoverButton"]:hover {background:var(--surface-2) !important; border-color:var(--faint) !important;}

/* ===== page header ===== */
.dp-head {margin:0 0 18px;}
.dp-head .eyebrow {font-size:.72rem; font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin-bottom:4px;}
.dp-head h1 {font-size:1.75rem; margin:0; padding:0; line-height:1.2;}
.dp-head .sub {color:var(--muted); font-size:.93rem; margin-top:6px; max-width:880px;}
.dp-hero {border-radius:16px; padding:24px 28px; color:#fff; margin-bottom:14px; background:linear-gradient(135deg,#0F3B39 0%,#115E59 100%);
  border:1px solid #0F3B39;}
.dp-hero .hi {font-size:.82rem; opacity:.8; font-weight:500;}
.dp-hero h1 {color:#fff; font-size:1.75rem; margin:4px 0 6px; padding:0;}
.dp-hero .lead {font-size:.97rem; opacity:.92; max-width:760px; line-height:1.55;}
.dp-hero .glass {display:flex; gap:0; margin-top:18px; flex-wrap:wrap; border-top:1px solid rgba(255,255,255,.14); padding-top:14px;}
.dp-hero .g {padding:0 28px 0 0; margin-right:28px; border-right:1px solid rgba(255,255,255,.14);} .dp-hero .g:last-child {border-right:0;}
.dp-hero .g .v {font-size:1.3rem; font-weight:700; font-variant-numeric:tabular-nums;} .dp-hero .g .l {font-size:.75rem; opacity:.75;}
.dp-strip {display:inline-flex; align-items:center; gap:6px; color:var(--muted); font-size:.76rem; margin:0 0 16px;}

/* ===== cards & kpis ===== */
.dp-kpi {background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:16px 18px; height:100%; box-shadow:0 1px 2px rgba(16,24,40,.04);}
.dp-kpi .top {display:flex; align-items:center; gap:8px;}
.dp-kpi .ic {width:30px; height:30px; border-radius:8px; display:flex; align-items:center; justify-content:center; background:var(--subtle); color:var(--body-2);}
.dp-kpi .lbl {font-size:.8rem; color:var(--muted); font-weight:500;}
.dp-kpi .val {font-size:1.6rem; font-weight:700; color:var(--ink); margin-top:10px; line-height:1.2; letter-spacing:-.02em;}
.dp-kpi .sub {font-size:.78rem; color:var(--muted); margin-top:3px;}
.dp-kpi .bar {height:4px; border-radius:99px; background:var(--subtle); margin-top:12px; overflow:hidden;}
.dp-kpi .bar > span {display:block; height:100%; border-radius:99px;}
.dp-card {background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:16px 18px;}
.dp-muted {color:var(--muted); font-size:.86rem;}
.dp-pill {display:inline-flex; align-items:center; gap:5px; padding:2px 9px; border-radius:6px; font-size:.74rem; font-weight:600;
  white-space:nowrap; margin:0 6px 4px 0; line-height:1.6;}
.dp-pill .msi {font-size:14px;}
.dp-dot {display:inline-block; width:7px; height:7px; border-radius:99px; margin-right:2px;}
.dp-ai {display:inline-flex; align-items:center; gap:5px; padding:2px 10px; border-radius:6px; font-size:.74rem; font-weight:600; color:var(--brand-fg);
  background:#F0FDFA; border:1px solid var(--brand-line); margin-right:6px; line-height:1.7;}
.dp-ai .msi {font-size:15px;}
.dp-check {display:inline-flex; align-items:center; gap:5px; padding:2px 10px; border-radius:6px; font-size:.74rem; font-weight:600;
  background:var(--green-bg); color:var(--green); border:1px solid var(--green-line); margin:0 6px 4px 0; line-height:1.7;}
.dp-check .msi {font-size:15px;} .dp-check.bad {background:var(--red-bg); color:var(--red); border-color:var(--red-line);}
.dp-why {background:var(--surface-2); border:1px solid var(--line); border-left:3px solid var(--brand); border-radius:8px; padding:11px 14px; font-size:.89rem; color:var(--body); line-height:1.6;}
.dp-why b {color:var(--ink);}
.dp-route {background:var(--surface); border:1px solid var(--line); color:var(--body); border-radius:8px; padding:9px 13px; font-size:.86rem; display:flex; gap:8px; align-items:center;}
.dp-route .msi {color:var(--brand); font-size:18px;}

/* ===== avatar + stepper ===== */
.dp-av {display:inline-flex; align-items:center; justify-content:center; border-radius:8px; color:var(--body); font-weight:600; flex:none;
  background:var(--subtle); border:1px solid var(--line-2); letter-spacing:.02em;}
.dp-who {display:flex; align-items:center; gap:14px;}
.dp-steps {display:flex; align-items:center; margin:12px 0 4px; max-width:600px;}
.dp-steps .s {display:flex; flex-direction:column; align-items:center; gap:4px; min-width:80px;}
.dp-steps .dot {width:22px; height:22px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:.7rem; font-weight:700;
  background:var(--surface); color:var(--faint); border:1.5px solid var(--line-3);}
.dp-steps .s.done .dot {background:var(--brand-50); color:var(--brand); border-color:var(--brand-line);}
.dp-steps .s.now .dot {background:var(--brand); color:#fff; border-color:var(--brand); box-shadow:0 0 0 4px rgba(15,118,110,.12);}
.dp-steps .s .t {font-size:.68rem; color:var(--faint); font-weight:500; text-align:center; line-height:1.15;}
.dp-steps .s.now .t {color:var(--ink); font-weight:600;} .dp-steps .s.done .t {color:var(--body);}
.dp-steps .ln {flex:1; height:1.5px; background:var(--line-2); margin-bottom:18px; min-width:14px;} .dp-steps .ln.done {background:var(--brand-line);}

/* ===== letter preview ===== */
.dp-paper {background:#fff; border:1px solid #E4E7EC; border-radius:8px; box-shadow:0 12px 32px rgba(16,24,40,.08); overflow:hidden; max-width:820px; margin:10px auto 4px;}
.dp-paper-head {background:#134E4A; color:#fff; padding:16px 32px;} .dp-paper-head.legal {background:#1D2939;}
.dp-paper-head .nm {font-size:1.08rem; font-weight:600;} .dp-paper-head .ad {font-size:.72rem; opacity:.85; margin-top:3px;}
.dp-paper-body {padding:22px 32px 24px; font-family:Georgia,"Times New Roman",serif; font-size:.93rem; line-height:1.65; color:#1D2939;}
.dp-paper-body .meta {color:#344054; margin-bottom:10px;} .dp-paper-body .subj {font-weight:700; margin:6px 0 12px;}
.dp-paper-body .txt {white-space:pre-wrap;}
.dp-paper-foot {border-top:1px solid #F2F4F7; padding:9px 32px; font-size:.7rem; color:#98A2B3; text-align:center;}
.dp-stamp {display:inline-block; border:1.5px solid #B54708; color:#B54708; border-radius:6px; padding:3px 10px; font-size:.68rem; font-weight:700; letter-spacing:.08em;}

/* ===== inbox list ===== */
.st-key-inbox [role="radiogroup"] {gap:6px; width:100%; display:flex; flex-direction:column;}
.st-key-inbox [role="radiogroup"] > div {width:100%; background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:10px 13px; cursor:pointer; transition:border-color .12s ease;}
.st-key-inbox [role="radiogroup"] > div:hover {border-color:var(--faint);}
.st-key-inbox [role="radiogroup"] > div:has(input:checked) {border-color:var(--brand); background:var(--brand-50); box-shadow:inset 3px 0 0 var(--brand);}
.st-key-inbox [role="radiogroup"] label > span:first-child {display:none;}
.st-key-inbox [role="radiogroup"] label {width:100%; margin:0; padding:0;}
.st-key-inbox [role="radiogroup"] label p {font-weight:600; color:var(--ink); font-size:.88rem;}
.st-key-inbox .stRadioCaption, .st-key-inbox [data-testid="stCaptionContainer"] {padding-left:0 !important; margin-left:0 !important;}
.st-key-inbox .stRadioCaption p {font-size:.76rem; color:var(--muted);}

/* ===== bordered containers ===== */
[class*="st-key-card"], [class*="st-key-tile-"] {background:var(--surface); border-radius:12px !important; border-color:var(--line) !important; box-shadow:0 1px 2px rgba(16,24,40,.04);}
[class*="st-key-tile-"] {gap:8px !important;} [class*="st-key-tile-"]:hover {border-color:var(--line-3) !important;}

/* ===== follow-ups board ===== */
.dp-col-head {display:flex; justify-content:space-between; align-items:center; padding:2px 2px 8px; margin-bottom:2px; font-weight:600; font-size:.84rem;
  color:var(--ink); border-bottom:2px solid var(--c);}
.dp-col-head .n {font-weight:600; font-size:.72rem; color:var(--body-2); background:var(--subtle); border-radius:6px; padding:1px 7px;}
.dp-col-sub {font-size:.72rem; color:var(--muted); margin:6px 2px 10px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.dp-tile {line-height:1.35; padding-bottom:16px;} .dp-tile .row {display:flex; gap:10px; align-items:center;}
.dp-tile .t {font-weight:600; font-size:.84rem; color:var(--ink); line-height:1.25;}
.dp-tile .a {font-weight:700; font-size:1rem; margin-top:8px; color:var(--ink);}
.dp-tile .m {font-size:.72rem; color:var(--muted); margin-top:3px;}

/* ===== attention tiles ===== */
.dp-attn {padding:2px 2px 0;} .dp-attn .top {display:flex; justify-content:space-between; align-items:flex-start;}
.dp-attn .ic {width:32px; height:32px; border-radius:8px; display:flex; align-items:center; justify-content:center; background:var(--subtle); color:var(--body-2);}
.dp-attn .ic.urgent {background:var(--amber-bg); color:var(--amber);}
.dp-attn .n {font-size:1.9rem; font-weight:700; line-height:1; color:var(--ink); font-variant-numeric:tabular-nums;}
.dp-attn .l {font-weight:600; color:var(--ink); margin-top:12px; font-size:.92rem;} .dp-attn .s {font-size:.78rem; color:var(--muted); margin-top:3px; min-height:2.3em;}

/* ===== advocate desk ===== */
.dp-adv {display:flex; gap:14px; align-items:center; background:var(--surface-2); border:1px solid var(--line); border-radius:12px; padding:12px 16px;}
.dp-adv .nm {font-weight:700; color:var(--ink);} .dp-adv .meta {font-size:.78rem; color:var(--muted);}
.dp-sla {font-size:.74rem; font-weight:600; color:var(--amber); background:var(--amber-bg); border:1px solid var(--amber-line); border-radius:6px; padding:2px 9px; white-space:nowrap;}

.dp-feed {font-size:.86rem; color:var(--body); padding:9px 0; border-bottom:1px solid var(--subtle);}
.dp-feed .w {display:inline-block; color:var(--muted); font-size:.74rem; min-width:86px; font-weight:500; font-variant-numeric:tabular-nums;}
.dp-feed .msi {font-size:16px; color:var(--faint); margin-right:6px; vertical-align:-3px;}
.dp-trace {font-family:ui-monospace, SFMono-Regular, Menlo, monospace; font-size:.77rem; background:var(--surface-2); color:var(--body); border:1px solid var(--line);
  border-radius:8px; padding:12px 14px; line-height:1.7;}
.dp-empty {text-align:center; padding:48px 20px; background:var(--surface); border:1px dashed var(--line-3); border-radius:12px;}
.dp-empty .i .msi {font-size:40px; color:var(--faint);} .dp-empty h3 {margin:8px 0 4px; font-size:1.1rem;} .dp-empty p {color:var(--muted);}
[data-testid="stTabs"] [role="tab"] {font-weight:600;}
[data-testid="stDialog"] [role="dialog"] {border-radius:16px !important;}

/* ===== source drawer ===== */
[role="dialog"]:has(.dp-drawer-mark) {position:fixed !important; top:0 !important; right:0 !important; left:auto !important; bottom:0 !important;
  margin:0 !important; height:100vh !important; max-height:100vh !important; width:min(900px, 94vw) !important; max-width:none !important;
  border-radius:16px 0 0 16px !important; animation:dpSlideIn .3s cubic-bezier(.2,.8,.2,1); overflow-y:auto;
  background:var(--surface) !important; z-index:1000005 !important; box-shadow:-24px 0 60px rgba(16,24,40,.22) !important; padding:26px 28px 18px !important;}
[data-testid="stDialog"]:has(.dp-drawer-mark) {z-index:1000004 !important;}
body:has([data-testid="stDialog"] [role="dialog"]) .dp-me, body:has([data-testid="stDialog"] [role="dialog"]) [class*="st-key-dp-bell"],
body:has([data-testid="stDialog"] [role="dialog"]) .st-key-dp-theme {display:none;}
header[data-testid="stHeader"] {left:252px !important; background:var(--bg) !important; border-bottom:0 !important; box-shadow:none !important; backdrop-filter:none !important;}
@keyframes dpSlideIn {from {transform:translateX(105%);} to {transform:translateX(0);}}
.dp-src-head {display:flex; gap:14px; align-items:flex-start; margin:-6px 0 12px;}
.dp-src-head .ic {width:44px; height:44px; border-radius:10px; background:var(--subtle); display:flex; align-items:center; justify-content:center; color:var(--body-2); flex:none;}
.dp-src-head .t {font-weight:700; font-size:1.02rem; color:var(--ink); line-height:1.3;} .dp-src-head .s {font-size:.8rem; color:var(--muted); margin-top:2px;}

/* ===== ask the law ===== */
.dp-law-hero {display:flex; gap:16px; align-items:center; padding:20px 22px; border-radius:12px; margin-bottom:12px; background:var(--surface); border:1px solid var(--line);}
.dp-law-hero .badge {width:44px; height:44px; border-radius:10px; display:flex; align-items:center; justify-content:center; background:var(--brand-50); color:var(--brand); flex:none;}
.dp-law-hero .h {font-size:1.1rem; font-weight:700; color:var(--ink);} .dp-law-hero .s {color:var(--muted); font-size:.88rem; margin-top:3px;}
.st-key-sugg [data-testid="stBaseButton-secondary"] {justify-content:flex-start !important; padding:13px 16px !important; min-height:54px;}
.st-key-sugg [data-testid="stBaseButton-secondary"] > div {justify-content:flex-start !important;}
.dp-q {display:flex; justify-content:flex-end; align-items:flex-end; gap:10px; margin:18px 0 10px;}
.dp-q .b {max-width:78%; background:var(--surface); border:1px solid var(--line); color:var(--ink); padding:10px 15px; border-radius:12px 12px 2px 12px; font-size:.92rem;}
.dp-a-head {display:flex; align-items:center; gap:8px; font-size:.84rem; margin-bottom:6px;}
.dp-a-head .lg {width:26px; height:26px; border-radius:7px; display:inline-flex; align-items:center; justify-content:center; background:var(--brand-50); color:var(--brand);}
.dp-a-head .lg .msi {font-size:16px;}
.dp-a-body {font-size:.95rem; line-height:1.7; color:var(--ink); padding:2px 2px 6px;}
.dp-ref {display:inline-flex; align-items:center; justify-content:center; min-width:17px; height:17px; padding:0 4px; margin:0 2px; border-radius:4px;
  background:var(--subtle); color:var(--body); font-size:.66rem; font-weight:700; vertical-align:super; border:1px solid var(--line-2);}
.dp-src-label {font-size:.7rem; font-weight:600; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin:10px 0 4px;}
.dp-src {display:flex; gap:12px; align-items:flex-start; padding:10px 12px; border:1px solid var(--line); border-radius:10px; background:var(--surface-2);}
.dp-src .n {width:22px; height:22px; border-radius:6px; background:var(--subtle); color:var(--body); border:1px solid var(--line-2); display:flex; align-items:center;
  justify-content:center; font-size:.72rem; font-weight:700; flex:none;}
.dp-src .t {font-weight:600; font-size:.85rem; color:var(--ink);} .dp-src .q {font-family:Georgia,serif; font-style:italic; font-size:.82rem; color:var(--body-2); margin-top:3px;}
.dp-src .m {font-size:.74rem; color:var(--muted); margin-top:4px; display:flex; align-items:center; gap:4px;} .dp-src .m .msi {font-size:14px;}
.dp-a-foot {font-size:.73rem; color:var(--muted); border-top:1px solid var(--subtle); padding-top:8px; margin-top:6px;}
.dp-doc {display:flex; gap:10px; align-items:center;} .dp-doc .msi {color:var(--body-2);}
.dp-doc .t {font-weight:600; font-size:.85rem; color:var(--ink);} .dp-doc .s {font-size:.72rem; color:var(--muted);}
[data-testid="stChatInput"] {border-radius:12px !important;}
</style>
"""


DARK_VARS = """<style>
:root { --brand-50:rgba(20,184,166,.12); --brand-fg:#2DD4BF; --brand-line:rgba(45,212,191,.35); --ink:#F2F4F7; --body:#D0D5DD; --body-2:#B4BCC8;
  --muted:#98A2B3; --faint:#667085; --line:#1F2937; --line-2:#243042; --line-3:#334155; --bg:#0B1120; --surface:#111827; --surface-2:#0F172A;
  --subtle:#1E293B; --glass:rgba(11,17,32,.88); --amber:#FDB022; --amber-bg:rgba(247,144,9,.14); --amber-line:rgba(247,144,9,.35);
  --red:#F97066; --red-bg:rgba(240,68,56,.14); --red-line:rgba(240,68,56,.35); --green:#47CD89; --green-bg:rgba(18,183,106,.14); --green-line:rgba(18,183,106,.35); }
.dp-hero {background:linear-gradient(135deg,#0B2E2C 0%,#0F4C47 100%) !important; border-color:#123F3B !important;}
[data-testid="stBaseButton-primary"] {background:#0F766E !important;}
.dp-paper {box-shadow:0 12px 32px rgba(0,0,0,.45) !important;}
</style>"""


def is_dark() -> bool:
    try:
        return (st.context.theme.type or "light") == "dark"
    except Exception:
        return False


def theme_switch() -> None:
    """A sun/moon button in the top bar. Streamlit remembers the choice per browser, so we store it and reload."""
    dark = is_dark()
    with st.container(key="dp-theme"):
        if st.button("", icon=":material/light_mode:" if dark else ":material/dark_mode:", key="theme-btn",
                     help="Switch to light mode" if dark else "Switch to dark mode"):
            target = "Light" if dark else "Dark"
            st.iframe(f"""<script>
const pages = ["", "approvals", "followups", "buyers", "law", "invoices", "activity", "settings"];
for (const p of pages) {{ window.parent.localStorage.setItem("stActiveTheme-/" + p + "-v2", JSON.stringify("{target}")); }}
window.parent.location.reload();
</script>""", height=1)


def icon(name: str, size: int | None = None) -> str:
    """A monochrome Material Symbols icon for use inside HTML. Accepts legacy emoji and maps them."""
    name = MS.get(name, name)
    style = f' style="font-size:{size}px"' if size else ""
    return f'<span class="msi"{style}>{name}</span>'


def setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    if is_dark():
        st.markdown(DARK_VARS, unsafe_allow_html=True)
    if store.get_profile() is None:  # first run: load the demo business with work already in progress
        store.reset_demo(seeded=True)


def topbar(active_path: str, notes: list[dict] | None = None) -> None:
    """Highlights the current page, shows the notifications bell and the signed-in business."""
    prof = store.get_profile()
    path = active_path or ""
    st.markdown(f"""<style>
[data-testid="stSidebarNavLink"][href$="/{path}"] {{background:var(--brand-50) !important;}}
[data-testid="stSidebarNavLink"][href$="/{path}"] span, [data-testid="stSidebarNavLink"][href$="/{path}"] p {{color:var(--brand-fg) !important; font-weight:600 !important;}}
[data-testid="stSidebarNavLink"][href$="/{path}"] [data-testid="stIconMaterial"] {{color:var(--brand-fg) !important;}}
[data-testid="stSidebarNavLink"][href$="/{path}"]:before {{content:""; position:absolute; left:-12px; top:8px; bottom:8px; width:3px; border-radius:0 3px 3px 0; background:var(--brand-fg);}}
</style>""", unsafe_allow_html=True)
    notes = notes or []
    urgent = sum(x.get("count", 1) for x in notes if x.get("urgent"))
    with st.container(key=f"dp-bell-{path or 'home'}"):  # a new key per page, so the panel closes after you navigate
        with st.popover(f":orange-badge[{urgent}]" if urgent else " ", icon=":material/notifications:"):
            st.markdown(f"<div class='dp-nt-h'>Notifications <span>{urgent} need you</span></div>", unsafe_allow_html=True)
            if not notes:
                st.caption("You're all caught up.")
            for x in notes:
                st.markdown(f"<div class='dp-nt'><div class='ic{' urgent' if x.get('urgent') else ''}'>{icon(x['icon'], 18)}</div>"
                            f"<div><div class='t'>{html.escape(x['title'])}</div><div class='s'>{html.escape(x['sub'])}</div></div></div>",
                            unsafe_allow_html=True)
                link(x["page"], f"{x['cta']} →")
    theme_switch()
    if prof:
        with st.sidebar:
            st.markdown(f"""<div class="dp-side-me">{avatar(prof.owner_name or prof.name, 34)}<div><div class="n">{html.escape(prof.owner_name or "Owner")}</div>
<div class="c">{html.escape(prof.name)}</div><div class="c">{html.escape(prof.udyam_number)} · {prof.category.value.title()} enterprise</div></div></div>""",
                        unsafe_allow_html=True)


def header(title: str, sub: str = "", eyebrow: str = "") -> None:
    st.markdown(f'<div class="dp-head"><div>{f"<div class=eyebrow>{eyebrow}</div>" if eyebrow else ""}<h1>{title}</h1>'
                f'{f"<div class=sub>{sub}</div>" if sub else ""}</div></div>', unsafe_allow_html=True)


def demo_strip() -> None:
    st.markdown(f'<div class="dp-strip">{icon("science", 15)}<span>Demo workspace · fictional data · today is {C.today():%d %b %Y} · '
                f'letters go to a local folder, not real email · not legal advice</span></div>', unsafe_allow_html=True)


def kpi(col, label: str, value: str, sub: str = "", accent: bool = False, icon: str = "", tone: str = BRAND,
        bar: float | None = None) -> None:
    ic = f'<div class="ic">{_icon(icon, 18)}</div>' if icon else ""
    color = RED[2] if tone.upper() in ("#DC2626", "#B42318", "#F04438") else BRAND
    br = (f'<div class="bar"><span style="width:{max(2, min(100, bar * 100)):.0f}%;background:{color}"></span></div>' if bar is not None else "")
    col.markdown(f'<div class="dp-kpi"><div class="top">{ic}<div class="lbl">{label}</div></div><div class="val">{value}</div>'
                 f'<div class="sub">{sub}</div>{br}</div>', unsafe_allow_html=True)


_icon = icon


def avatar(name: str, size: int = 40) -> str:
    words = [w for w in name.replace("&", " ").split() if w[:1].isalpha()]
    ini = (words[0][0] + (words[1][0] if len(words) > 1 else "")).upper() if words else "?"
    return f'<span class="dp-av" style="width:{size}px;height:{size}px;font-size:{size * .36:.0f}px">{ini}</span>'


STEPPER = [(1, "Friendly"), (2, "Firm"), (3, "Tax note"), (4, "Legal notice"), (5, "ODR filing")]


def stepper(current: int) -> str:
    """The escalation ladder with the current step highlighted: shows how far this buyer has gone."""
    out = []
    for i, (n, t) in enumerate(STEPPER):
        cls = "done" if n < current else "now" if n == current else ""
        if i:
            out.append(f'<div class="ln {"done" if n <= current else ""}"></div>')
        out.append(f'<div class="s {cls}"><div class="dot">{"✓" if n < current else n}</div><div class="t">{t}</div></div>')
    return f'<div class="dp-steps">{"".join(out)}</div>'


def pill(text: str, fg: str = NEUTRAL[0], bg: str = NEUTRAL[1]) -> str:
    return f'<span class="dp-pill" style="color:{fg};background:{bg}">{text}</span>'


def badge(text: str, bg: str, fg: str) -> str:  # older call order: text, background, foreground
    return pill(text, fg, bg)


def step_pill(step: int) -> str:
    label, fg, bg = STEP_META.get(int(step or 0), STEP_META[0])
    return pill(f"Step {step} · {label}" if step else label, fg, bg)


def queue_pill(status: str) -> str:
    label, _ic, fg, bg, _n, dot = QUEUE_META.get(status, (status, "", NEUTRAL[0], NEUTRAL[1], "", NEUTRAL[2]))
    return pill(f'<span class="dp-dot" style="background:{dot}"></span>{label}', fg, bg)


def status_badge(status: str) -> str:
    t, bg, fg = STATUS_STYLE.get(status, (status, NEUTRAL[1], NEUTRAL[0]))
    return pill(t, fg, bg)


def coverage_badge(cov: str) -> str:
    t, bg, fg = COVERAGE_STYLE.get(cov, (cov, NEUTRAL[1], NEUTRAL[0]))
    return pill(t, fg, bg)


def lakh(x) -> str:
    """Short Indian amount for tight spaces: ₹18.3L, ₹1.2Cr, ₹16,757."""
    v = float(x or 0)
    if v >= 1e7:
        return f"₹{v / 1e7:.1f}Cr"
    if v >= 1e5:
        return f"₹{v / 1e5:.1f}L"
    return inr(v)


def model_name(by: str | None) -> str:
    if not by:
        return "AI"
    if by == "safe template":
        return "safe template"
    return {"deepseek/deepseek-v4.1-flash": "DeepSeek V4.1 Flash", "z-ai/glm-5.3:free": "GLM 5.3",
            "nvidia/nemotron-3.5-super-vl:free": "Nemotron 3.5"}.get(by, by.split("/")[-1])


def ai_badge(by: str | None) -> str:
    if by == "safe template":
        return pill(f"{icon('verified_user', 14)} Safe template (the AI draft failed a check)", AMBER[0], AMBER[1])
    if by in (None, "owner"):
        return pill(f"{icon('edit', 14)} Edited by you")
    return (f'<span class="dp-ai" title="Written by {model_name(by)}, then checked by DuesPilot\'s rule checker">'
            f'{icon("auto_awesome")} AI draft</span>')


CHECKS = ["Amounts match the calculator", "Invoice numbers correct", "Only allowed law sections", "Tone fits the step"]


def check_chips(critic: dict | None) -> str:
    if not critic:
        return ""
    if critic.get("passed"):
        return f'<span class="dp-check" title="{" · ".join(CHECKS)}">{icon("verified")} {len(CHECKS)}/{len(CHECKS)} checks passed</span>'
    issues = critic.get("issues", [])
    return (f'<span class="dp-check bad" title="{html.escape(" · ".join(issues))}">{icon("error")} {len(issues)} check(s) failed: '
            f'{html.escape(issues[0][:60]) if issues else ""}</span>')


def letter(profile: dict, to_name: str, to_org: str, subject: str, body: str, on: date | str | None = None, footer: str = "",
           legal: bool = False) -> str:
    """The letter as the buyer will see it: letterhead, date, addressee, subject, body (same layout as the PDF)."""
    on = date.fromisoformat(on) if isinstance(on, str) else (on or C.today())
    own_block = bool(re.search(r"^\s*(date:|to,)", (body or "")[:500], re.I | re.M))  # a formal notice carries its own block
    if own_block:
        meta = f'<div class="subj">{html.escape(subject or "")}</div>'
    else:
        meta = (f'<div class="meta">{on:%d %B %Y}<br>To: {html.escape(to_name)}, {html.escape(to_org)}</div>'
                f'<div class="subj">Subject: {html.escape(subject or "")}</div>')
    foot = f'<div class="dp-paper-foot">{footer}</div>' if footer else ""
    return (f'<div class="dp-paper"><div class="dp-paper-head{" legal" if legal else ""}"><div class="nm">{html.escape(profile.get("name", ""))}</div>'
            f'<div class="ad">{html.escape(profile.get("address", ""))} · Udyam {html.escape(profile.get("udyam_number", ""))} · '
            f'GSTIN {html.escape(profile.get("gstin", ""))}</div></div><div class="dp-paper-body">{meta}'
            f'<div class="txt">{html.escape(body or "")}</div></div>{foot}</div>')


def empty(ic: str, title: str, text: str) -> None:
    st.markdown(f'<div class="dp-empty"><div class="i">{icon(ic)}</div><h3>{title}</h3><p>{text}</p></div>', unsafe_allow_html=True)


def money(x) -> str:
    return inr(x)


def d(s: str | date | None) -> str:
    if not s:
        return "-"
    return (date.fromisoformat(s) if isinstance(s, str) else s).strftime("%d %b %Y")


def link(page: str, label: str, icon: str | None = None, **kw) -> None:
    """st.page_link that degrades to a hint when the page runs outside the navigation (e.g. in tests)."""
    try:
        st.page_link(page, label=label, icon=icon, **kw)
    except Exception:
        st.caption(label)


def go(page: str) -> None:
    try:
        st.switch_page(page)
    except Exception:  # outside the navigation (tests): just rerun
        st.rerun()
