"""Step 5: retrieval. Each stage can be switched on/off so its effect can be measured (ablation).

  dense    meaning search in fpd-dense
  filter   restrict to the app(s) named in the question (metadata filter)
  hybrid   + keyword search in fpd-sparse, merged with Reciprocal Rank Fusion
  rerank   cross-encoder (bge-reranker-v2-m3) re-scores the candidates
  gate     refuse before calling the LLM when the best rerank score is too low
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from fpd import config as C
from fpd import store

# Popular apps that are NOT in the corpus: naming one triggers an explicit refusal (or a note).
OTHER_APPS = ["uber", "airbnb", "facebook", "tinder", "paypal", "venmo", "lyft", "doordash", "twitch",
              "duolingo", "chatgpt", "openai", "google maps", "gmail", "apple music", "disney+", "hulu",
              "prime video", "swiggy", "zomato", "phonepe", "paytm", "netflix party"]
# Also ordinary words: only counted when Capitalised in the question.
OTHER_APPS_CAPITALISED = ["Threads", "Signal", "Steam", "Ola", "Hinge", "Bumble", "Disney"]


@dataclass
class RetrievalConfig:
    namespace: str = C.ACTIVE_NAMESPACE
    filter: bool = True
    hybrid: bool = False           # keyword search measured: no gain once reranking is on
    rerank: bool = True
    gate: bool = True
    top_k: int = C.TOP_K_FINAL
    candidates: int = C.TOP_K_CANDIDATES
    min_score: float = C.RERANK_MIN_SCORE
    use_cache: bool = True
    name: str = "v2"


@dataclass
class Retrieval:
    hits: list[dict]
    apps: list[str]
    refused: bool = False
    reason: str = ""
    latency_ms: int = 0
    trace: dict = field(default_factory=dict)


_SECTIONS: dict[str, list[tuple[int, int, str]]] = {}
_DATES: dict[str, str] = {}


def version_date(file: str) -> str:
    """Archive date from the manifest (kept outside the index so it can be refreshed without re-embedding)."""
    if not _DATES and C.MANIFEST.exists():
        import json
        _DATES.update({d["file"]: d.get("version_date") or "" for d in json.loads(C.MANIFEST.read_text())})
    return _DATES.get(file, "")


def section_at(file: str, pos: int) -> str:
    """Heading path containing a character offset (display metadata for chunkers that don't keep one)."""
    if file not in _SECTIONS:
        from fpd.chunking import sections
        _SECTIONS[file] = sections((C.CLEAN_DIR / file).read_text(encoding="utf-8"))
    best = ""
    for s, e, path in _SECTIONS[file]:
        if s <= pos < e:
            best = path
    return best


def detect_apps(question: str) -> tuple[list[str], list[str]]:
    """Return (apps in corpus, apps NOT in corpus) mentioned in the question."""
    low = re.sub(r"[^\w.+\s]", " ", f" {question.lower()} ")
    found = []
    for app, aliases in C.APP_ALIASES.items():
        hit = any(re.search(rf"(?<![\w]){re.escape(a)}(?![\w])", low) for a in aliases)
        hit = hit or any(re.search(p, question) for p in C.APP_CONTEXT_PATTERNS.get(app, []))
        if hit:
            found.append(app)
    other = [o for o in OTHER_APPS if re.search(rf"(?<![\w]){re.escape(o)}(?![\w])", low)]
    other += [o.lower() for o in OTHER_APPS_CAPITALISED if re.search(rf"\b{o}\b", question)]
    return found, other


def rrf(lists: list[list[dict]], k: int = C.RRF_K, weights: list[float] | None = None) -> list[dict]:
    """Weighted Reciprocal Rank Fusion: score = Σ w/(k + rank). Robust to different score scales."""
    weights = weights or [1.0] * len(lists)
    scores, keep = {}, {}
    for w, hits in zip(weights, lists):
        for rank, h in enumerate(hits, 1):
            scores[h["id"]] = scores.get(h["id"], 0.0) + w / (k + rank)
            keep.setdefault(h["id"], h)
    return [{**keep[i], "rrf": s} for i, s in sorted(scores.items(), key=lambda x: -x[1])]


def _candidates(question: str, cfg: RetrievalConfig, flt: dict | None, n: int) -> list[dict]:
    """Dense top-n, plus (hybrid) sparse top-n/2. With rerank on, the reranker sees the full
    union, so a keyword hit can never push a good meaning hit out. Without rerank, the lists
    are merged by weighted RRF (keywords count less, they are noisier on legal prose)."""
    dense = store.search(C.DENSE_INDEX, cfg.namespace, question, top_k=n, flt=flt)
    if not cfg.hybrid:
        return dense
    sparse = store.search(C.SPARSE_INDEX, cfg.namespace, question, top_k=max(n // 2, 5), flt=flt)
    return rrf([dense, sparse], weights=[1.0, C.SPARSE_WEIGHT])


def retrieve(question: str, cfg: RetrievalConfig) -> Retrieval:
    t0 = time.perf_counter()
    apps, other = detect_apps(question) if cfg.filter else ([], [])
    if cfg.filter and other and not apps:
        return Retrieval([], [], True, f"not_in_corpus:{','.join(other)}", int((time.perf_counter() - t0) * 1000))

    if cfg.filter and len(apps) >= 2:                      # compare question: retrieve per app, then merge
        per_app = max(2, cfg.top_k // len(apps))
        pools = {a: _candidates(question, cfg, {"app": {"$eq": a}}, cfg.candidates // len(apps) + 5) for a in apps}
        if cfg.rerank:
            pools = {a: store.rerank(question, p, per_app + 2, cfg.use_cache) for a, p in pools.items()}
        hits = []
        for i in range(per_app + 2):                       # interleave so every app is represented
            hits += [p[i] for p in pools.values() if i < len(p)]
        hits = hits[: max(cfg.top_k, per_app * len(apps))]
    else:
        flt = {"app": {"$eq": apps[0]}} if apps else None
        cands = _candidates(question, cfg, flt, cfg.candidates if (cfg.hybrid or cfg.rerank) else cfg.top_k)
        hits = store.rerank(question, cands, cfg.top_k, cfg.use_cache) if cfg.rerank else cands[:cfg.top_k]

    for h in hits:
        if not h.get("section"):
            h["section"] = section_at(h["file"], int(h["start"]) + 1)
        h["version_date"] = version_date(h["file"]) or h.get("version_date", "")
    ret = Retrieval(hits, apps, latency_ms=int((time.perf_counter() - t0) * 1000))
    ret.trace["cache_hit"] = any(h.get("rerank_cached") for h in hits)
    if other:
        ret.trace["not_in_corpus"] = other
    if cfg.rerank:
        best = max(((h.get("rerank_score") or 0.0) for h in hits), default=0.0)
        if any(h.get("rerank_failed") for h in hits):
            best = 1.0                                   # rerank down: don't let the gate refuse everything
            ret.trace["rerank_failed"] = True
        ret.trace["best_rerank"] = round(best, 4)
        if cfg.gate and best < cfg.min_score:
            ret.refused, ret.reason = True, f"low_relevance:{best:.3f}"
    return ret


ABLATION = [
    RetrievalConfig(namespace="A_fixed", filter=False, hybrid=False, rerank=False, gate=False, name="v1 baseline: fixed chunks, dense"),
    RetrievalConfig(filter=False, hybrid=False, rerank=False, gate=False, name="+ semantic chunks (winner)"),
    RetrievalConfig(filter=True, hybrid=False, rerank=False, gate=False, name="+ app filter"),
    RetrievalConfig(filter=True, hybrid=True, rerank=False, gate=False, name="(exp) + keyword wRRF"),
    RetrievalConfig(filter=True, hybrid=True, rerank=True, gate=False, name="(exp) + keyword + rerank"),
    RetrievalConfig(filter=True, hybrid=False, rerank=True, gate=False, name="+ rerank"),
    RetrievalConfig(filter=True, hybrid=False, rerank=True, gate=True, name="v2 final: + safety gate"),
]
