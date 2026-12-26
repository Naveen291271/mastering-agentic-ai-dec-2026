"""'Ask the Law': answer an owner's question from the official law texts only, with citations.

Layer 1 (gate): if retrieval finds nothing relevant, refuse without calling the AI.
Layer 2 (prompt): the AI must answer only from the passages and say NOT_FOUND otherwise.
Layer 3 (check): every citation in the answer must be one of the retrieved passages.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from duespilot.law.search import LawHit, search_law
from duespilot.llm import LLMUnavailable, structured

QA_SYSTEM = """You answer a small business owner's question about Indian delayed-payment law using ONLY the numbered passages.
Rules: if the passages do not contain the answer, set not_found=true and leave answer empty. Otherwise answer in plain
English in at most 110 words, direct answer first. After each claim put the passage number like [1]. Never give legal advice
beyond what the passages say; no guesses about other laws. citations = the passage numbers you used."""


class LawAnswer(BaseModel):
    not_found: bool
    answer: str = Field(default="", max_length=1200)
    citations: list[int] = Field(default_factory=list)


NOT_FOUND = ("I couldn't find this in the law texts DuesPilot uses (MSMED Act 2006, Income-tax Act 2025 s.37, RBI and MSME "
             "notices). Please check with your CA.")


def ask(question: str) -> dict:
    hits, found = search_law(question, top_n=4)
    if not found:
        return {"answer": NOT_FOUND, "not_found": True, "sources": [], "by": "gate (no AI call)", "hits": hits}
    passages = "\n\n".join(f"[{i + 1}] ({h.cite}) {h.text[:1100]}" for i, h in enumerate(hits))
    try:
        a, meta = structured(QA_SYSTEM, f"PASSAGES:\n{passages}\n\nQUESTION: {question}", LawAnswer, purpose="law_qa", max_tokens=2000)
    except LLMUnavailable:
        top = hits[0]
        return {"answer": f"AI is unavailable right now. The most relevant provision is {top.cite}:\n\n> {top.text[:600]}...",
                "not_found": False, "sources": [_src(top, 1)], "by": "fallback (top passage)", "hits": hits}
    if a.not_found or not a.answer.strip():
        return {"answer": NOT_FOUND, "not_found": True, "sources": [], "by": meta["model"], "hits": hits}
    used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", a.answer)} | set(a.citations))
    valid = [n for n in used if 1 <= n <= len(hits)]
    answer = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(hits) else "", a.answer)
    return {"answer": answer, "not_found": False, "sources": [_src(hits[n - 1], n) for n in valid] or [_src(hits[0], 1)],
            "by": meta["model"] + (" (cached)" if meta["cached"] else ""), "hits": hits}


def _src(h: LawHit, n: int) -> dict:
    return {"n": n, "cite": h.cite, "heading": h.heading, "url": h.url, "text": h.text, "score": round(h.score, 3)}
