"""Pinecone access: index creation, idempotent upserts, embeddings, cached reranking.

Indexes are "integrated": Pinecone embeds the `chunk_text` field itself with a hosted model,
so we send text, not vectors.
  fpd-dense   llama-text-embed-v2, 1024 dims, cosine      (meaning search)
  fpd-sparse  pinecone-sparse-english-v0, dotproduct      (keyword search)
One namespace per chunking strategy, so strategies never mix.
"""
from __future__ import annotations

import hashlib
import json
import time
from functools import lru_cache

import numpy as np
from pinecone import Pinecone

from fpd import config as C

UPSERT_BATCH = 90          # Pinecone integrated upsert limit is 96 records per call
EMBED_BATCH = 90
META_FIELDS = ["app", "doc_type", "file", "section", "start", "end", "tokens", "source_url", "version_date"]


@lru_cache(maxsize=1)
def pc() -> Pinecone:
    if not C.PINECONE_API_KEY:
        raise RuntimeError("PINECONE_API_KEY missing in .env")
    return Pinecone(api_key=C.PINECONE_API_KEY)


def _transient(e: Exception) -> bool:
    """Retry only rate limits (429), server errors (5xx) and network failures."""
    status = getattr(e, "status", None) or getattr(e, "status_code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    name = type(e).__name__.lower()
    return any(x in name for x in ("connection", "timeout", "network"))


def _retry(fn, *a, tries: int = 5, **kw):
    for k in range(tries):
        try:
            return fn(*a, **kw)
        except Exception as e:
            if k == tries - 1 or not _transient(e):
                raise
            time.sleep(min(30, 2 * 2 ** k))


def ensure_index(name: str, model: str, metric: str, dimension: int | None = None) -> None:
    if name in [i.name for i in pc().list_indexes()]:
        return
    embed = {"model": model, "field_map": {"text": C.TEXT_FIELD}, "metric": metric}
    if dimension:
        embed["dimension"] = dimension
    pc().create_index_for_model(name=name, cloud=C.PC_CLOUD, region=C.PC_REGION, embed=embed, timeout=300)


@lru_cache(maxsize=4)
def index(name: str):
    return pc().Index(name=name)


def health() -> tuple[bool, str]:
    """Startup check for the app: index exists and the active namespace has data."""
    try:
        names = [i.name for i in pc().list_indexes()]
        if C.DENSE_INDEX not in names:
            return False, f"Pinecone index '{C.DENSE_INDEX}' not found. Run: uv run python -m fpd.build_index"
        n = namespace_count(C.DENSE_INDEX, C.ACTIVE_NAMESPACE)
        if n == 0:
            return False, f"Namespace '{C.ACTIVE_NAMESPACE}' is empty. Run: uv run python -m fpd.build_index --only {C.ACTIVE_NAMESPACE}"
        return True, f"{n} passages indexed"
    except Exception as e:
        return False, f"Can't reach Pinecone: {type(e).__name__}"


def namespace_count(index_name: str, namespace: str) -> int:
    stats = index(index_name).describe_index_stats()
    ns = getattr(stats, "namespaces", None) or {}
    info = ns.get(namespace) if hasattr(ns, "get") else None
    if info is None:
        return 0
    return int(info.get("vector_count", 0) if isinstance(info, dict) else getattr(info, "vector_count", 0) or 0)


def content_hash(chunks: list[dict]) -> str:
    h = hashlib.sha1()
    for c in chunks:
        h.update(f"{c['id']}|{c['start']}|{c['end']}|{c['text']}".encode())
    return h.hexdigest()[:16]


def _index_manifest() -> dict:
    p = C.DATA / "index_manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def upsert_chunks(index_name: str, namespace: str, chunks: list[dict]) -> None:
    """Idempotent: skipped only if the namespace holds exactly this content (hash + count).
    If the content changed, the namespace is wiped first so no stale text/offsets/ids remain."""
    manifest, key, digest = _index_manifest(), f"{index_name}/{namespace}", content_hash(chunks)
    count = namespace_count(index_name, namespace)
    if manifest.get(key) == digest and count == len(chunks):
        print(f"  {key}: up to date ({len(chunks)} records, hash {digest}), skipping")
        return
    idx = index(index_name)
    if count:
        _retry(idx.delete, delete_all=True, namespace=namespace)
        for _ in range(30):
            if namespace_count(index_name, namespace) == 0:
                break
            time.sleep(2)
    for i in range(0, len(chunks), UPSERT_BATCH):
        recs = [{"_id": c["id"], C.TEXT_FIELD: c["text"], **{k: c[k] for k in META_FIELDS}} for c in chunks[i:i + UPSERT_BATCH]]
        _retry(idx.upsert_records, namespace=namespace, records=recs)
        print(f"  {index_name}/{namespace}: {min(i + UPSERT_BATCH, len(chunks))}/{len(chunks)}", end="\r")
    print()
    for _ in range(30):                                 # wait until searchable
        if namespace_count(index_name, namespace) >= len(chunks):
            break
        time.sleep(3)
    manifest[key] = digest
    (C.DATA / "index_manifest.json").write_text(json.dumps(manifest, indent=2))


def embed_passages(texts: list[str], cache_name: str) -> np.ndarray:
    """Dense embeddings for the semantic chunker, cached on disk (costly to recompute)."""
    C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(("\n\x00".join(texts)).encode()).hexdigest()[:16]
    path = C.CACHE_DIR / f"emb_{cache_name}_{key}.npy"
    if path.exists():
        return np.load(path)
    out = []
    for i in range(0, len(texts), EMBED_BATCH):
        res = _retry(pc().inference.embed, model=C.DENSE_MODEL, inputs=texts[i:i + EMBED_BATCH],
                     parameters={"input_type": "passage", "truncate": "END"})
        out += [r["values"] if isinstance(r, dict) else r.values for r in res.data]
    arr = np.asarray(out, dtype=np.float32)
    np.save(path, arr)
    return arr


def search(index_name: str, namespace: str, query: str, top_k: int, flt: dict | None = None) -> list[dict]:
    q = {"inputs": {"text": query}, "top_k": top_k}
    if flt:
        q["filter"] = flt
    res = _retry(index(index_name).search, namespace=namespace, query=q, fields=[C.TEXT_FIELD, *META_FIELDS])
    hits = res.result.hits if hasattr(res, "result") else res["result"]["hits"]
    out = []
    for h in hits:
        f = dict(h.fields if hasattr(h, "fields") else h["fields"])
        out.append({"id": h.id if hasattr(h, "id") else h["_id"], "score": float(h.score if hasattr(h, "score") else h["_score"]),
                    "text": f.pop(C.TEXT_FIELD), **f})
    return out


def rerank(query: str, hits: list[dict], top_n: int, use_cache: bool = True) -> list[dict]:
    """Cross-encoder rerank, cached by (query, candidate ids) to protect the monthly quota."""
    if not hits:
        return []
    C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    texts = [hashlib.sha1(h["text"].encode()).hexdigest()[:10] for h in hits]
    key = hashlib.sha1(json.dumps([C.RERANK_MODEL, query, [h["id"] for h in hits], texts, top_n]).encode()).hexdigest()[:20]
    path = C.CACHE_DIR / "rerank" / f"{key}.json"
    # Legacy key (before text/model were added). Valid only while the indexed content is unchanged,
    # which upsert_chunks guarantees via the content hash in data/index_manifest.json.
    legacy = C.CACHE_DIR / "rerank" / f"{hashlib.sha1(json.dumps([query, [h['id'] for h in hits], top_n]).encode()).hexdigest()[:20]}.json"
    cached = use_cache and (path.exists() or legacy.exists())
    if cached:
        order = json.loads((path if path.exists() else legacy).read_text())
    else:
        try:
            res = _retry(pc().inference.rerank, model=C.RERANK_MODEL, query=query,
                         documents=[{"id": h["id"], "text": h["text"]} for h in hits], rank_fields=["text"],
                         top_n=top_n, return_documents=False, parameters={"truncate": "END"})
        except Exception as e:  # quota exhausted / outage: degrade to the dense order, never fail the request
            print(f"rerank unavailable ({type(e).__name__}); using dense order")
            return [{**h, "rerank_score": None, "rerank_cached": False, "rerank_failed": True} for h in hits[:top_n]]
        order = [[int(r.index), float(r.score)] for r in res.data]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(order))
    return [{**hits[i], "rerank_score": s, "rerank_cached": cached} for i, s in order]
