"""One door to the AI models (OpenRouter), with the safety rails a production agent needs:

- Structured output: replies are parsed into a Pydantic model; one automatic repair attempt on bad JSON.
- Retries with backoff for transient errors, then a fallback model chain (free models).
- Response cache (SQLite): the same prompt + model is never paid for twice (dev, evals, demo reruns).
- Budget guard: paid calls stop once the recorded spend reaches BUDGET_STOP_USD (course credit protection).
- Offline mode (DUESPILOT_OFFLINE=1): raises LLMUnavailable so callers fall back to safe templates.
- LangSmith tracing happens automatically through LangChain when LANGSMITH_TRACING=true.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from duespilot import config as C

T = TypeVar("T", bound=BaseModel)
_lock = threading.Lock()


class LLMUnavailable(RuntimeError):
    """No model could answer (offline mode, budget reached, or every model failed)."""


_schema_done: set[str] = set()


class _Conn:
    """sqlite3 connection that commits AND closes on exit (sqlite3's own context manager never closes)."""

    def __enter__(self) -> sqlite3.Connection:
        self.con = sqlite3.connect(C.LLM_CACHE_DB, timeout=30)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA busy_timeout=30000")
        if str(C.LLM_CACHE_DB) not in _schema_done:
            self.con.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, model TEXT, out TEXT, created REAL)")
            self.con.execute("CREATE TABLE IF NOT EXISTS spend (ts REAL, model TEXT, tin INTEGER, tout INTEGER, usd REAL, purpose TEXT)")
            _schema_done.add(str(C.LLM_CACHE_DB))
        return self.con

    def __exit__(self, et, ev, tb) -> None:
        with closing(self.con):
            if et is None:
                self.con.commit()


def _db() -> _Conn:
    return _Conn()


def total_spend() -> float:
    with _db() as con:
        return float(con.execute("SELECT COALESCE(SUM(usd),0) FROM spend").fetchone()[0])


def spend_summary() -> dict:
    with _db() as con:
        rows = con.execute("SELECT model, COUNT(*), SUM(tin), SUM(tout), SUM(usd) FROM spend GROUP BY model").fetchall()
    return {m: {"calls": n, "tokens_in": ti, "tokens_out": to, "usd": round(u or 0, 4)} for m, n, ti, to, u in rows}


def _record(model: str, tin: int, tout: int, purpose: str) -> None:
    # unknown paid model: assume an expensive price so the budget guard fails closed
    pin, pout = (0.0, 0.0) if model.endswith(":free") else C.PRICES_PER_M.get(model, (1.0, 5.0))
    usd = (tin * pin + tout * pout) / 1e6
    with _lock, _db() as con:
        con.execute("INSERT INTO spend VALUES (?,?,?,?,?,?)", (time.time(), model, tin, tout, usd, purpose))


def _client(model: str, max_tokens: int):
    from langchain_openai import ChatOpenAI

    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise LLMUnavailable("OPENROUTER_API_KEY missing")
    return ChatOpenAI(model=model, base_url=C.OPENROUTER_BASE_URL, api_key=key, temperature=C.LLM_TEMPERATURE,
                      timeout=C.LLM_TIMEOUT_S, max_retries=0, max_tokens=max_tokens,
                      default_headers={"X-Title": "DuesPilot (course project)"},
                      model_kwargs={"response_format": {"type": "json_object"}},
                      # Reasoning models "think" first; keep it short and hidden so the JSON answer is never cut off.
                      extra_body={"reasoning": {"effort": "low", "exclude": True}})


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _is_transient(e: Exception) -> bool:
    s = f"{type(e).__name__} {e}".lower()
    return bool(re.search(r"\b(429|502|503|504)\b|rate.?limit|timeout|timed out|temporarily|connection|overloaded", s))


def structured(
    system: str,
    user: str,
    schema: type[T],
    purpose: str,
    models: list[str] | None = None,
    max_tokens: int = 3000,
    use_cache: bool = True,
) -> tuple[T, dict]:
    """Ask a model for JSON matching `schema`. Returns (parsed object, meta{model, cached, latency_ms})."""
    if C.OFFLINE:
        raise LLMUnavailable("offline mode")
    chain = models or [C.PRIMARY_MODEL, *C.FALLBACK_MODELS]
    schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
    sys_full = (f"{system}\n\nReply with ONE JSON object only (no markdown), matching this JSON schema:\n{schema_json}")
    errors: list[str] = []
    for model in chain:
        paid = not model.endswith(":free")  # fail closed: anything not explicitly free counts against the budget
        if paid and total_spend() >= C.BUDGET_STOP_USD:
            errors.append(f"{model}: budget stop reached (${C.BUDGET_STOP_USD})")
            continue
        key = hashlib.sha256(json.dumps([model, sys_full, user, C.LLM_TEMPERATURE]).encode()).hexdigest()
        if use_cache:
            with _db() as con:
                row = con.execute("SELECT out FROM cache WHERE k=?", (key,)).fetchone()
            if row:
                try:
                    return schema.model_validate_json(row[0]), {"model": model, "cached": True, "latency_ms": 0}
                except ValidationError:
                    pass
        msgs = [("system", sys_full), ("user", user)]
        for attempt in range(C.LLM_MAX_RETRIES + 1):
            t0 = time.time()
            try:
                resp = _client(model, max_tokens).invoke(msgs)
                usage = (resp.response_metadata or {}).get("token_usage") or {}
                _record(model, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), purpose)
                try:
                    obj = schema.model_validate(_extract_json(resp.content))
                except (ValidationError, json.JSONDecodeError) as ve:
                    # one repair round: show the model its own error (budget re-checked first)
                    if paid and total_spend() >= C.BUDGET_STOP_USD:
                        raise LLMUnavailable(f"{model}: budget stop reached (${C.BUDGET_STOP_USD})") from ve
                    msgs = msgs + [("assistant", str(resp.content)[:4000]),
                                   ("user", f"That JSON did not match the schema: {str(ve)[:600]}. Reply again with corrected JSON only.")]
                    resp = _client(model, max_tokens).invoke(msgs)
                    usage = (resp.response_metadata or {}).get("token_usage") or {}
                    _record(model, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), purpose + ":repair")
                    obj = schema.model_validate(_extract_json(resp.content))
                if use_cache:
                    with _lock, _db() as con:
                        con.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?)", (key, model, obj.model_dump_json(), time.time()))
                return obj, {"model": model, "cached": False, "latency_ms": int((time.time() - t0) * 1000)}
            except LLMUnavailable:
                raise
            except Exception as e:
                errors.append(f"{model}#{attempt}: {type(e).__name__}: {str(e)[:160]}")
                if _is_transient(e) and attempt < C.LLM_MAX_RETRIES:
                    time.sleep(1.5 * 2 ** attempt)
                    continue
                break
    raise LLMUnavailable("; ".join(errors[:2] + errors[-2:]) or "no model available")
