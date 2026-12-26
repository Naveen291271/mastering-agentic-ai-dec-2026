"""Law search tool (RAG retrieval): Pinecone meaning-search + reranker + "not found" gate,
with a local BM25 keyword fallback so the app never breaks if Pinecone is unreachable.

Same pattern as the Week 2 Fine Print Decoder (integrated embeddings, bge reranker, score gate),
applied to a small corpus of official law texts.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from functools import lru_cache

from duespilot import config as C

TEXT_FIELD = "chunk_text"
META = ["doc", "title", "url", "cite", "heading"]


@dataclass
class LawHit:
    id: str
    cite: str
    heading: str
    title: str
    url: str
    text: str
    score: float  # rerank score (0..1) or BM25-normalised score
    source: str  # "pinecone" | "bm25"


@lru_cache(maxsize=1)
def chunks() -> list[dict]:
    p = C.LAW_DIR / "chunks.json"
    if not p.exists():
        from duespilot.law.corpus import build

        build()
    return json.loads(p.read_text())


# ---------------- Pinecone ----------------
@lru_cache(maxsize=1)
def _pc():
    import os

    from pinecone import Pinecone

    key = os.getenv("PINECONE_API_KEY")
    if not key:
        raise RuntimeError("PINECONE_API_KEY missing")
    return Pinecone(api_key=key)


def _retry(fn, *a, tries=4, **kw):
    for k in range(tries):
        try:
            return fn(*a, **kw)
        except Exception as e:
            status = getattr(e, "status", None) or getattr(e, "status_code", None)
            if "RESOURCE_EXHAUSTED" in str(e):  # monthly quota gone: retrying can't help
                raise
            transient = (isinstance(status, int) and (status == 429 or status >= 500)) or any(
                x in type(e).__name__.lower() for x in ("connection", "timeout"))
            if k == tries - 1 or not transient:
                raise
            time.sleep(2 * 2 ** k)


def build_index() -> int:
    """Create the index if needed and upsert all chunks (idempotent by content hash)."""
    pc = _pc()
    if C.PINECONE_INDEX not in [i.name for i in pc.list_indexes()]:
        pc.create_index_for_model(name=C.PINECONE_INDEX, cloud="aws", region="us-east-1",
                                  embed={"model": C.EMBED_MODEL, "field_map": {"text": TEXT_FIELD}, "metric": "cosine"},
                                  timeout=300)
    idx = pc.Index(name=C.PINECONE_INDEX)
    cs = chunks()
    digest = hashlib.sha1(json.dumps(["v2-heading", [[c["id"], c["text"]] for c in cs]]).encode(), usedforsecurity=False).hexdigest()[:12]
    manifest = C.LAW_DIR / "index_manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()).get("digest") == digest:
        return len(cs)
    try:
        _retry(idx.delete, delete_all=True, namespace=C.PINECONE_NAMESPACE)
    except Exception:  # noqa: S110 - namespace may not exist yet
        pass
    # v2: embed "citation + heading + text" so the search knows what each section is ABOUT
    # (v1 embedded the bare text, and "who decides disputes?" missed s.18 "Reference to Facilitation Council").
    recs = [{"_id": c["id"], TEXT_FIELD: f"{c['cite']}. {c['heading']}. {c['text']}", **{k: c[k] for k in META}} for c in cs]
    for i in range(0, len(recs), 90):
        _retry(idx.upsert_records, namespace=C.PINECONE_NAMESPACE, records=recs[i:i + 90])
    for _ in range(30):
        st = idx.describe_index_stats()
        ns = (getattr(st, "namespaces", None) or {}).get(C.PINECONE_NAMESPACE)
        n = (ns.get("vector_count") if isinstance(ns, dict) else getattr(ns, "vector_count", 0)) if ns else 0
        if n >= len(recs):
            break
        time.sleep(2)
    manifest.write_text(json.dumps({"digest": digest, "count": len(recs)}))
    return len(recs)


def legal_rewrite(query: str) -> str:
    """Query rewriting (v3): append the statute's own words for plain-English terms, e.g.
    'file a case' -> '... (reference facilitation council dispute)'. Deterministic, free, explainable."""
    extra = []
    for t in _tok(query):
        for w in _EXPAND.get(t, "").split():
            if w not in extra:
                extra.append(w)
    return f"{query} ({' '.join(extra)})" if extra else query


def _pinecone_search(query: str, top_k: int, top_n: int) -> list[LawHit]:
    idx = _pc().Index(name=C.PINECONE_INDEX)
    if set(_tok(query)) & _DOMAIN:  # only rewrite questions that are about delayed payments
        query = legal_rewrite(query)
    res = _retry(idx.search, namespace=C.PINECONE_NAMESPACE, query={"inputs": {"text": query}, "top_k": top_k},
                 fields=[TEXT_FIELD, *META])
    hits = res.result.hits if hasattr(res, "result") else res["result"]["hits"]
    cands = []
    for h in hits:
        f = dict(h.fields if hasattr(h, "fields") else h["fields"])
        cands.append({"id": h.id if hasattr(h, "id") else h["_id"], "text": f.pop(TEXT_FIELD), **f})
    # Hybrid (v3): add the best keyword matches to the candidate pool before reranking, so plain-English questions
    # ("where can I file a case?") still bring the right section (s.18) to the reranker.
    have = {c["id"] for c in cands}
    by_id = {c["id"]: c for c in chunks()}
    for kh in _bm25_search(query, 6, require_topic=False):
        if kh.id not in have and kh.id in by_id:
            c = by_id[kh.id]
            cands.append({"id": c["id"], "text": f"{c['cite']}. {c['heading']}. {c['text']}", **{k: c[k] for k in META}})
    if not cands:
        return []
    order, model = _rerank(query, cands, top_n)
    out = []
    for idx_, score_ in order:
        r = type("R", (), {"index": idx_, "score": score_})
        c = cands[int(r.index)]
        body = c["text"].split(". ", 2)[-1] if c["text"].startswith(c["cite"]) else c["text"]
        out.append(LawHit(c["id"], c["cite"], c["heading"], c["title"], c["url"], body, float(r.score), f"pinecone:{model}"))
    return out


_EXHAUSTED_F = None


def _exhausted() -> dict:
    f = C.RUNTIME_DIR / "rerank_exhausted.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _mark_exhausted(model: str) -> None:
    import datetime as _dt

    f = C.RUNTIME_DIR / "rerank_exhausted.json"
    d = _exhausted()
    d[model] = _dt.date.today().strftime("%Y-%m")
    f.write_text(json.dumps(d))


def _rerank(query: str, cands: list[dict], top_n: int) -> tuple[list[list], str]:
    """Rerank with the first model that still has quota this month. Results are cached on disk, so repeats
    and eval re-runs never spend quota."""
    import datetime as _dt

    month = _dt.date.today().strftime("%Y-%m")
    last_err: Exception | None = None
    for model in C.RERANK_MODELS:
        key = hashlib.sha1(json.dumps([model, query, [c["id"] for c in cands], top_n]).encode(), usedforsecurity=False).hexdigest()[:20]
        cache_f = C.RUNTIME_DIR / "rerank_cache" / f"{key}.json"
        if cache_f.exists():
            return json.loads(cache_f.read_text()), model
        if _exhausted().get(model) == month:
            continue
        try:
            rr = _retry(_pc().inference.rerank, model=model, query=query,
                        documents=[{"id": c["id"], "text": c["text"]} for c in cands], rank_fields=["text"], top_n=top_n,
                        return_documents=False, parameters={"truncate": "END"})
        except Exception as e:
            if "RESOURCE_EXHAUSTED" in str(e) or "rerank request limit" in str(e):
                _mark_exhausted(model)
                last_err = e
                continue
            raise
        order = [[int(r.index), float(r.score)] for r in rr.data]
        cache_f.parent.mkdir(parents=True, exist_ok=True)
        cache_f.write_text(json.dumps(order))
        return order, model
    raise RuntimeError(f"all rerank models exhausted this month ({last_err})")


# ---------------- BM25 fallback ----------------
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to in for and or is are be by on with any as that this from at shall which such".split())


def _tok(s: str) -> list[str]:
    return [t for t in _TOKEN.findall(s.lower()) if t not in _STOP]


# Offline fallback only: owners' words -> the statute's words (v2; v1 BM25 missed "file a case" -> s.18 etc.)
_EXPAND = {
    "interest": "compound interest monthly rests three times bank rate", "late": "delayed payment fails appointed day",
    "accepted": "acceptance deemed acceptance objection delivery", "accept": "acceptance deemed acceptance objection",
    "case": "reference facilitation council dispute", "file": "reference facilitation council", "complaint": "reference council dispute",
    "court": "reference council arbitration", "credit": "period agreed writing forty five days", "days": "period agreed days",
    "deduction": "deduction actual payment tax year", "tax": "deduction income tax", "contract": "agreement notwithstanding",
    "traders": "retail wholesale trade priority sector lending", "supplier": "supplier micro small enterprise memorandum",
}
_DOMAIN = {"buyer", "buyers", "supplier", "msme", "msmes", "msmed", "enterprise", "enterprises", "payment", "pay", "paid", "pays",
           "interest", "council", "deduction", "accept", "accepted", "acceptance", "appointed", "credit", "dues", "award",
           "arbitration", "trader", "traders", "invoice", "objects", "objection", "facilitation", "supply", "rbi",
           "customer", "customers", "owed", "owes", "owe"}
BM25_MIN = 3.0


def _expand(q: str) -> list[str]:
    toks = _tok(q)
    return toks + [w for t in toks for w in _tok(_EXPAND.get(t, ""))]


@lru_cache(maxsize=1)
def _bm25():
    from rank_bm25 import BM25Okapi

    cs = chunks()
    return BM25Okapi([_tok(c["heading"] + " " + c["cite"] + " " + c["text"]) for c in cs]), cs


def _bm25_search(query: str, top_n: int, require_topic: bool = True) -> list[LawHit]:
    bm, cs = _bm25()
    scores = bm.get_scores(_expand(query))
    order = sorted(range(len(cs)), key=lambda i: -scores[i])
    out, seen = [], set()
    on_topic = bool(set(_tok(query)) & _DOMAIN) or not require_topic
    for i in order:
        if scores[i] <= 0 or cs[i]["cite"] in seen:
            continue
        seen.add(cs[i]["cite"])
        # score in 0..1 for the gate: absolute BM25 strength, zeroed when the question is off-topic
        norm = min(float(scores[i]) / (2 * BM25_MIN), 1.0) if on_topic else 0.0
        out.append(LawHit(cs[i]["id"], cs[i]["cite"], cs[i]["heading"], cs[i]["title"], cs[i]["url"], cs[i]["text"], norm, "bm25"))
        if len(out) == top_n:
            break
    return out


# ---------------- public API ----------------
_CACHE: dict[str, list[LawHit]] = {}
REMOTE_TIMEOUT_S = 25  # a hung network call must never freeze the agent or the UI (v3 fix)
REMOTE_COOLDOWN_S = 120  # after a remote failure, use local search for 2 minutes before trying Pinecone again
_REMOTE_DOWN_UNTIL = 0.0
_POOL = None


def _with_timeout(fn, *a):
    import concurrent.futures as cf

    global _POOL
    if _POOL is None:
        _POOL = cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="law")
    return _POOL.submit(fn, *a).result(timeout=REMOTE_TIMEOUT_S)


def search_law(query: str, top_n: int = C.RERANK_TOP_N, allow_remote: bool = True) -> tuple[list[LawHit], bool]:
    """Return (hits, found). found=False means the best evidence is too weak (the 'not found' gate)."""
    global _REMOTE_DOWN_UNTIL
    key = f"{query}|{top_n}|{allow_remote}"
    if key in _CACHE:
        hits = _CACHE[key]
    else:
        hits = []
        if allow_remote and not C.OFFLINE and time.time() >= _REMOTE_DOWN_UNTIL:
            try:
                # ask the reranker for extra candidates, then keep at most 1 chunk per citation (diversity:
                # v1 let three PIB press-release chunks push the statute itself out of the top results)
                raw = _with_timeout(_pinecone_search, query, C.RETRIEVE_TOP_K, top_n * 3)
                seen: set[str] = set()
                for h in raw:
                    if h.cite not in seen:
                        hits.append(h)
                        seen.add(h.cite)
                hits = hits[:top_n]
            except Exception as e:  # degrade, never fail; circuit breaker skips remote for a cooldown
                _REMOTE_DOWN_UNTIL = time.time() + REMOTE_COOLDOWN_S
                print(f"[law] Pinecone unavailable ({type(e).__name__}); using local keyword search for {REMOTE_COOLDOWN_S}s")
        if hits:
            _CACHE[key] = hits  # cache only real remote results, so Pinecone is retried after the cooldown
        else:
            hits = _bm25_search(query, top_n)
    if not hits:
        return [], False
    on_topic = bool(set(_tok(query)) & _DOMAIN)
    src = hits[0].source
    if src.startswith("pinecone"):
        gate = C.RERANK_GATES.get(src.split(":", 1)[1], C.RAG_GATE)
        if not on_topic:
            gate *= 10  # no delayed-payment words in the question: demand much stronger evidence
    else:
        gate = 0.35  # bm25: on-topic and reasonably strong (tuned on rag.json)
    return hits, hits[0].score >= gate


def get_section(cite_prefix: str) -> LawHit | None:
    """Exact lookup by citation (e.g. 'MSMED Act 2006, s.16'), used by the message writer."""
    for c in chunks():
        if c["cite"] == cite_prefix or c["cite"].startswith(cite_prefix + "(") or c["cite"].startswith(cite_prefix + " "):
            return LawHit(c["id"], c["cite"], c["heading"], c["title"], c["url"], c["text"], 1.0, "exact")
    return None


if __name__ == "__main__":
    print("indexed", build_index())
    for q in ["what interest can I charge if the buyer pays late?", "can a trader claim delayed payment interest?",
              "when is an invoice deemed accepted?", "what is the capital of France?"]:
        hs, ok = search_law(q)
        print(f"\nQ: {q}  found={ok}")
        for h in hs[:3]:
            print(f"   {h.score:.3f} [{h.source}] {h.cite}")
