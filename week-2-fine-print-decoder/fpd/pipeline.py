"""The RAG pipeline as a LangGraph state machine:

    retrieve ──► gate ──► generate ──► END
                   └────► refuse  ──► END

The "I don't know" path is an explicit node, not an afterthought.
"""
from __future__ import annotations

import json
import logging
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from fpd import config as C
from fpd.generator import PROMPT_V2, QuotaExhausted, citations, generate, is_refusal
from fpd.retriever import RetrievalConfig, retrieve

log = logging.getLogger("fpd")


class State(TypedDict, total=False):
    question: str
    cfg: RetrievalConfig
    prompt: str
    hits: list
    apps: list
    refused: bool
    reason: str
    answer: str
    model: str
    cached: bool
    deadline_s: float
    not_in_corpus: list
    rerank_cached: bool
    retrieval_ms: int
    generation_ms: int
    error: str


def _retrieve(s: State) -> State:
    r = retrieve(s["question"], s.get("cfg") or RetrievalConfig())
    return {"hits": r.hits, "apps": r.apps, "refused": r.refused, "reason": r.reason, "retrieval_ms": r.latency_ms,
            "not_in_corpus": r.trace.get("not_in_corpus", []), "rerank_cached": r.trace.get("cache_hit", False)}


def _route(s: State) -> str:
    return "refuse" if s.get("refused") else "generate"


def _refuse(s: State) -> State:
    reason = s.get("reason", "")
    if reason.startswith("not_in_corpus"):
        apps = reason.split(":", 1)[1].replace(",", ", ").title()
        msg = (f"{C.NOT_FOUND} {apps} isn't in my library. I cover: "
               f"{', '.join(C.APPS.values())}.")
    else:
        msg = C.NOT_FOUND
    return {"answer": msg, "model": "", "generation_ms": 0}


def _generate(s: State) -> State:
    t0 = time.perf_counter()
    try:
        g = generate(s["question"], s["hits"], s.get("prompt") or PROMPT_V2, deadline_s=s.get("deadline_s", 120))
    except QuotaExhausted:
        return {"answer": "", "error": "quota", "generation_ms": 0}
    except Exception as e:  # keep the app usable: show sources even if generation fails
        log.warning("generation failed: %s", e)
        return {"answer": "", "error": str(e)[:200], "generation_ms": 0}
    return {"answer": g["answer"], "model": g["model"], "cached": g["cached"],
            "generation_ms": int((time.perf_counter() - t0) * 1000)}


def build_graph():
    g = StateGraph(State)
    g.add_node("retrieve", _retrieve)
    g.add_node("generate", _generate)
    g.add_node("refuse", _refuse)
    g.add_edge(START, "retrieve")
    g.add_conditional_edges("retrieve", _route, {"generate": "generate", "refuse": "refuse"})
    g.add_edge("generate", END)
    g.add_edge("refuse", END)
    return g.compile()


GRAPH = build_graph()


def ask(question: str, cfg: RetrievalConfig | None = None, prompt: str | None = None, deadline_s: float = 120) -> State:
    out = GRAPH.invoke({"question": question, "cfg": cfg or RetrievalConfig(), "prompt": prompt or PROMPT_V2,
                        "deadline_s": deadline_s})
    if out.get("not_in_corpus") and out.get("apps") and out.get("answer"):
        names = ", ".join(n.title() for n in out["not_in_corpus"])
        out["answer"] += f"\n\n_Note: {names} isn't in my library, so this covers only {', '.join(out['apps'])}._"
    out["is_refusal"] = bool(out.get("answer")) and is_refusal(out["answer"])
    out["citations"] = citations(out.get("answer", ""))
    log.info(json.dumps({"q": question, "apps": out.get("apps"), "refused": out.get("refused"),
                         "hits": [h["id"] for h in out.get("hits", [])], "model": out.get("model"),
                         "retrieval_ms": out.get("retrieval_ms"), "generation_ms": out.get("generation_ms")}))
    return out
