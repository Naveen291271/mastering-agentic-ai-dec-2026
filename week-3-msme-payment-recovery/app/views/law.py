"""Ask the law: a legal research assistant that answers only from official texts and opens the exact page behind every citation."""
from __future__ import annotations

import html
import json
import re

import components as cp
import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.law import sources as S
from duespilot.law.qa import ask

prof = store.get_profile()


def _clean(t: str) -> str:
    """Start a quoted snippet at a sentence or word boundary (chunks can begin mid-word)."""
    t = t.split(": ", 1)[1] if ": " in t[:120] and t[:1].isupper() and not t[:3].strip()[:1].isdigit() else t
    if t[:1].islower():
        k = t.find(". ")
        t = t[k + 2:] if 0 <= k < 200 else t[t.find(" ") + 1:]
    return t
CHUNKS = json.loads((C.LAW_DIR / "chunks.json").read_text())
SUGGEST = [("percent", "My buyer paid 60 days late. What interest can I claim?"), ("inventory_2", "When is my invoice deemed accepted?"),
           ("receipt_long", "Does a late-paying buyer lose its tax deduction?"), ("account_balance", "Can I go to the Facilitation Council?")]

st.session_state.setdefault("law_hist", [])
if "law_q" in st.session_state:
    q0 = st.session_state.pop("law_q")
    with st.spinner("Searching the official texts and writing the answer…"):
        st.session_state["law_hist"].append((q0, ask(q0)))

_, hdr, _ = st.columns([0.12, 1, 0.12])
with hdr:
    ui.header("Ask the law", "Plain-English answers about late payments, written only from official texts. Every answer opens the exact page it "
          "came from.", eyebrow="AI legal assistant")

_, main, _ = st.columns([0.12, 1, 0.12])
with main:
    with st.container(key="lawbar"):
        l1, l2 = st.columns([4, 1.2], vertical_alignment="center")
        l1.markdown(f"<div class='dp-strip' style='margin:0'>{ui.icon('verified_user', 16)}<span>Answers only from {len(S.DOCS)} official sources: "
                    f"MSMED Act 2006, Income-tax Act 2025, RBI and PIB notices</span></div>", unsafe_allow_html=True)
        with l2.popover("View sources", icon=":material/library_books:", width="stretch"):
            st.markdown("<div class='dp-nt-h'>Official sources</div>", unsafe_allow_html=True)
            for url, d in S.DOCS.items():
                pages = f"{S.page_count(url)} pages" if d["kind"] == "pdf" else "web page"
                r1, r2 = st.columns([4, 1.4], vertical_alignment="center")
                r1.markdown(f"<div class='dp-doc'>{ui.icon('picture_as_pdf' if d['kind'] == 'pdf' else 'language')}<div><div class='t'>"
                            f"{html.escape(d['short'])}</div><div class='s'>{html.escape(d['issuer'].split('·')[0].strip())} · {pages}</div></div></div>",
                            unsafe_allow_html=True)
                if r2.button("Open", key=f"lib-{d['file']}", width="stretch"):
                    first = next((c for c in CHUNKS if c["url"] == url), None) if d["kind"] == "html" else None
                    cp.source_drawer({"url": url, "cite": d["short"], "text": first["text"] if first else None, "label": "Relevant section"})
    st.write("")
    if not st.session_state["law_hist"]:
        first = html.escape((prof.owner_name or "there").split()[0]) if prof else "there"
        st.markdown(f"""<div class="dp-law-hero"><div class="badge">{ui.icon('gavel', 24)}</div><div><div class="h">What would you like to know, {first}?</div>
            <div class="s">Ask about payment deadlines, interest, tax rules or the Facilitation Council. You'll get a short answer with the
            exact section and page.</div></div></div>""", unsafe_allow_html=True)
        with st.container(key="sugg"):
            g = st.columns(2)
            for i, (ic, text) in enumerate(SUGGEST):
                if g[i % 2].button(text, icon=f":material/{ic}:", key=f"sg-{i}", width="stretch"):
                    st.session_state["law_q"] = text
                    st.rerun()
    for qi, (question, r) in enumerate(st.session_state["law_hist"]):
        st.markdown(f"<div class='dp-q'><div class='b'>{html.escape(question)}</div>{ui.avatar(prof.owner_name if prof else 'You', 32)}</div>",
                    unsafe_allow_html=True)
        with st.container(border=True, key=f"card-ans-{qi}"):
            n_src = len(r["sources"])
            head = (f"Answered from {n_src} official source{'s' if n_src != 1 else ''}" if not r.get("not_found") else "Not covered by the official texts")
            st.markdown(f"<div class='dp-a-head'><span class='lg'>{ui.icon('gavel')}</span><b>DuesPilot</b><span class='dp-muted'>· {head}</span></div>",
                        unsafe_allow_html=True)
            body = html.escape(r["answer"]).replace("\n", "<br>")
            body = re.sub(r"\[(\d+)\]", r"<sup class='dp-ref'>\1</sup>", body)
            st.markdown(f"<div class='dp-a-body'>{body}</div>", unsafe_allow_html=True)
            if r["sources"]:
                st.markdown("<div class='dp-src-label'>Sources</div>", unsafe_allow_html=True)
            for s in r["sources"]:
                d = S.doc_for(s["url"]) or {"kind": "html", "short": s["cite"]}
                page = S.locate(s["url"], s["text"]) if d["kind"] == "pdf" else None
                where = f"page {page}" if page else "official web page"
                c1, c2 = st.columns([5, 1.5], vertical_alignment="center")
                c1.markdown(f"<div class='dp-src'><span class='n'>{s['n']}</span><div><div class='t'>{html.escape(s['cite'])} · "
                            f"<span class='dp-muted'>{html.escape(s['heading'])}</span></div><div class='q'>“{html.escape(_clean(s['text'])[:170])}…”</div>"
                            f"<div class='m'>{ui.icon('picture_as_pdf' if d['kind'] == 'pdf' else 'language')} {html.escape(d['short'])} · {where}</div></div></div>",
                            unsafe_allow_html=True)
                if c2.button("View source", icon=":material/open_in_new:", key=f"src-{qi}-{s['n']}", width="stretch"):
                    cp.source_drawer(s)
            st.markdown(f"<div class='dp-a-foot'>AI answer from the passages above · {html.escape(ui.model_name(r['by'].split(' ')[0]))} · "
                        f"not legal advice</div>", unsafe_allow_html=True)

q = st.chat_input("Ask about deadlines, interest, tax rules or the Facilitation Council…")
if q:
    st.session_state["law_q"] = q
    st.rerun()
