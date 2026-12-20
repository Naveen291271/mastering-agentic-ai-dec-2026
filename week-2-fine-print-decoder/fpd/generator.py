"""Step 6: grounded answer generation through OpenRouter (OpenAI-compatible API).

Responses are cached on disk keyed by (model, messages) so evals, demos and reruns do not
spend the free daily request quota twice.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from fpd import config as C

PROMPT_V2 = f"""You are Fine Print Decoder. You explain what apps' Terms of Service and Privacy Policies say, in plain English, for everyday users.

Use ONLY the numbered passages provided. Rules:
1. If the passages do not state the answer to the specific question, reply with exactly: "{C.NOT_FOUND}" You may add one sentence on what the passages do say about a closely related point, with its citation. Never guess or use outside knowledge.
2. Cite every factual sentence with the passage number in square brackets, e.g. [2]. Only cite passages that support the sentence.
3. Start with the direct answer (Yes / No / It depends / the fact), then 1-3 short sentences of explanation. Under 120 words.
4. If the question compares apps, answer for each app separately, one short line each.
5. Quote at most one short key phrase. Do not give legal advice."""

# Naive-RAG baseline prompt: minimal, but told how to say "not found" so refusals are scored fairly.
PROMPT_V1 = ("Answer the user's question using the context below. If the context does not contain the answer, "
             f"say: \"{C.NOT_FOUND}\"")


def format_passages(hits: list[dict]) -> str:
    return "\n\n".join(
        f"[{i}] ({h['app']} · {h['doc_type']}{' · ' + h['section'] if h.get('section') else ''})\n"
        f"{h['text'].split(chr(10), 1)[-1].strip()}"
        for i, h in enumerate(hits, 1))


def _llm(model: str) -> ChatOpenAI:
    return ChatOpenAI(model=model, api_key=C.OPENROUTER_API_KEY, base_url=C.OPENROUTER_BASE_URL,
                      temperature=C.LLM_TEMPERATURE, max_tokens=C.LLM_MAX_TOKENS, timeout=45, max_retries=0,
                      extra_body={"reasoning": C.LLM_REASONING},
                      default_headers={"X-Title": "Fine Print Decoder"})


class QuotaExhausted(RuntimeError):
    pass


_COOLDOWN: dict[str, float] = {}      # model -> time until which it is skipped (upstream congestion)
COOLDOWN_S = 600


def _status(e: Exception):
    return getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)


def generate(question: str, hits: list[dict], prompt: str = PROMPT_V2, use_cache: bool = True,
             deadline_s: float = 120) -> dict:
    """Returns {answer, model, cached, latency_ms}. Tries the pinned model, then fallbacks.
    latency_ms covers the whole call (failed attempts and waits included)."""
    t_start = time.perf_counter()
    messages = [SystemMessage(prompt), HumanMessage(f"Passages:\n\n{format_passages(hits)}\n\nQuestion: {question}")]
    key_src = json.dumps([m.content for m in messages]) + f"|max{C.LLM_MAX_TOKENS}"   # old, cut-off answers aren't reused
    models = [C.LLM_MODEL, *C.LLM_FALLBACKS]
    paths = {m: C.CACHE_DIR / "llm" / f"{hashlib.sha1((m + key_src).encode()).hexdigest()[:24]}.json" for m in models}
    if use_cache:                                  # any model's cached answer counts (no live call)
        for m in models:
            if paths[m].exists():
                return {**json.loads(paths[m].read_text()), "cached": True}
    last_err = None
    now = time.time()
    order = [m for m in models if _COOLDOWN.get(m, 0) <= now] or models
    for model in order:
        path = paths[model]
        for attempt in range(2):
            if time.perf_counter() - t_start > deadline_s:
                raise RuntimeError(f"Generation timed out after {deadline_s:.0f}s: {last_err}")
            try:
                msg = _llm(model).invoke(messages)
                answer = (msg.content or "").strip()
                if not answer:
                    raise RuntimeError("empty answer")
                out = {"answer": answer, "model": model, "latency_ms": int((time.perf_counter() - t_start) * 1000)}
                if (msg.response_metadata or {}).get("finish_reason") == "length":
                    out["truncated"] = True                     # hit the output limit: show it, but don't cache it
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(out))
                return {**out, "cached": False}
            except Exception as e:  # rate limit / provider error
                last_err = e
                msg, status = str(e).lower(), _status(e)
                if "free-models-per-day" in msg or "per-day" in msg:
                    raise QuotaExhausted("OpenRouter free daily limit reached") from e
                if "upstream" in msg or "timeout" in type(e).__name__.lower() or "timed out" in msg:
                    _COOLDOWN[model] = time.time() + COOLDOWN_S   # congested → skip for a while
                    break
                if (status == 429 or (isinstance(status, int) and status >= 500)) and attempt == 0:
                    time.sleep(5)                               # one short retry, never after the last attempt
                    continue
                break  # non-retryable for this model → try fallback
    raise RuntimeError(f"Generation failed: {last_err}")


_REFUSAL = re.compile(r"\b(i\s+(couldn't|could not|can't|cannot|didn't|did not)\s+find|"
                      r"(the\s+)?(passages|documents|context)\s+(do(es)?\s+not|don't|doesn't)\s+(say|state|mention|contain|cover|specify|include|provide))")


def is_refusal(answer: str) -> bool:
    """True if the answer opens by declining (tolerant of curly quotes and phrasing variants)."""
    head = answer.replace("’", "'").replace("‘", "'").lower().strip()[:160]
    return bool(_REFUSAL.search(head))


def citations(answer: str) -> list[int]:
    return [int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)]
