"""Fine Print Decoder: Streamlit chat UI.   Run: uv run streamlit run app.py"""
from __future__ import annotations

import html
import logging
import re

import streamlit as st

from fpd import config as C
from fpd import store
from fpd.pipeline import ask
from fpd.retriever import detect_apps

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
st.set_page_config(page_title="Fine Print Decoder", page_icon="📜", layout="centered")

EXAMPLES = [
    "Can Instagram use my photos in ads?",
    "Can I share my Netflix account with friends?",
    "Do Netflix and Spotify both let them raise prices?",
]
FOLLOW_UP = re.compile(r"^\s*(what|how)\s+about\b|^\s*(and|also)\b|\b(them|they|their|it)\b", re.I)


@st.cache_resource(ttl=300)
def health() -> tuple[bool, str]:
    return store.health()


with st.sidebar:
    st.header("📜 Fine Print Decoder")
    st.caption("Plain-English answers from the real Terms of Service and Privacy Policies, with the clause quoted.")
    st.markdown("**Apps covered (15)**  \n" + " · ".join(C.APPS.values()))
    ok, msg = health()
    (st.success if ok else st.error)(msg)
    st.divider()
    st.caption("Source: Open Terms Archive (ODC-By); archive date shown per passage. Not legal advice.")
    if st.button("Clear chat", use_container_width=True):
        st.session_state.messages, st.session_state.last_apps = [], []

st.title("What did I actually agree to?")
st.caption("Ask about any of the 15 apps. Answers come only from their documents; if it's not there, I say so.")

st.session_state.setdefault("messages", [])
st.session_state.setdefault("last_apps", [])

for c, ex in zip(st.columns(len(EXAMPLES)), EXAMPLES):
    if c.button(ex, use_container_width=True):
        st.session_state.pending = ex


def safe_markdown(answer: str) -> str:
    """LLM output: drop images and links (prompt-injection hardening), bold the [n] citations."""
    answer = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", answer)
    answer = re.sub(r"\[([^\]]+)\]\((?:https?|javascript|data):[^)]*\)", r"\1", answer)
    # bold each run of citations as one unit: "[1][3]" -> "**[1][3]**" (bolding each separately renders "****")
    cite = r"\[\d{1,2}(?:,\s*\d{1,2})*\]"
    return re.sub(rf"({cite}(?:\s*{cite})*)", r"**\1**", answer)


def render_sources(hits: list[dict], cited: list[int], refused: bool) -> None:
    if not hits:
        return
    label = f"Closest passages ({len(hits)}), not an answer" if refused else f"Sources ({len(hits)} passages)"
    with st.expander(label, expanded=False):
        for i, h in enumerate(hits, 1):
            mark = " ✅ cited" if i in cited else ""
            date = f" · archived {html.escape(h['version_date'])}" if h.get("version_date") else ""
            url = html.escape(h.get("source_url", ""), quote=True)
            st.markdown(f"**[{i}] {html.escape(h['app'])} · {html.escape(h['doc_type'])}**{mark}  \n"
                        f"<small>{html.escape(h.get('section') or '')}{date} · "
                        f"<a href=\"{url}\" target=\"_blank\" rel=\"noopener\">open document</a></small>",
                        unsafe_allow_html=True)
            body = h["text"].split("\n", 1)[-1].strip()
            st.text(body[:1200] + ("…" if len(body) > 1200 else ""))


def with_context(question: str) -> str:
    """Follow-ups like 'what about Spotify?' or 'can they sell it?' reuse the previous question's context."""
    apps, _ = detect_apps(question)
    prev = next((m["content"] for m in reversed(st.session_state.messages) if m["role"] == "user"), "")
    if prev and FOLLOW_UP.search(question):
        if apps and re.match(r"^\s*(what|how)\s+about\b", question, re.I):
            return f"{prev} (asked about {', '.join(apps)} instead)"
        if not apps and st.session_state.last_apps:
            return f"{question} (about {', '.join(st.session_state.last_apps)}; previous question: {prev})"
    return question


for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m["role"] == "assistant":
            render_sources(m.get("hits", []), m.get("cited", []), m.get("refused", False))
            if m.get("meta"):
                st.caption(m["meta"])

question = st.chat_input("e.g. Can TikTok sell my data?") or st.session_state.pop("pending", None)
if question:
    effective = with_context(question)
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Reading the fine print…"):
            try:
                C.require_keys()
                out = ask(effective, deadline_s=45)
            except Exception as e:  # never crash the UI
                logging.exception("ask failed")
                out = {"answer": "", "error": f"{type(e).__name__}", "hits": []}
        hits = out.get("hits", [])
        refused = bool(out.get("refused") or out.get("is_refusal"))
        if out.get("error") == "quota":
            answer = ("⚠️ The free AI model's daily limit is reached, so I can't write a summary right now. "
                      "Here are the most relevant clauses I found:")
        elif out.get("error"):
            answer = ("⚠️ I couldn't reach the AI model just now. Here are the most relevant clauses I found:"
                      if hits else f"⚠️ Something went wrong ({out['error']}). Please try again.")
        else:
            answer = safe_markdown(out.get("answer", ""))
        st.markdown(answer)
        render_sources(hits, out.get("citations", []), refused)
        meta = " · ".join(x for x in [
            f"retrieval {out['retrieval_ms']} ms" if out.get("retrieval_ms") is not None else "",
            ("answer cached" if out.get("cached") else f"answer {out['generation_ms']/1000:.1f} s") if out.get("generation_ms") else "",
            f"model {out['model'].split('/')[-1]}" if out.get("model") else "",
            "apps: " + ", ".join(out["apps"]) if out.get("apps") else "",
            "follow-up context used" if effective != question else "",
        ] if x)
        st.caption(meta)
    if out.get("apps"):
        st.session_state.last_apps = out["apps"]
    st.session_state.messages += [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer, "hits": hits, "cited": out.get("citations", []),
         "refused": refused, "meta": meta}]
