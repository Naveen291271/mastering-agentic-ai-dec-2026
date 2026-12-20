"""Chunker-independent retrieval metrics using gold evidence spans (char offsets)."""
from __future__ import annotations

import json
from functools import lru_cache

from fpd import config as C


@lru_cache(maxsize=64)
def _doc(file: str) -> str:
    return (C.CLEAN_DIR / file).read_text(encoding="utf-8")


def golden_hash() -> str:
    """Fingerprint of the frozen golden set; stored in every eval output."""
    import hashlib
    return hashlib.sha1((C.EVAL_DIR / "golden_set.json").read_bytes()).hexdigest()[:12]


def load_golden(split: str | None = None) -> list[dict]:
    items = json.loads((C.EVAL_DIR / "golden_set.json").read_text())
    for q in items:
        # one entry per required piece of evidence; each entry lists every acceptable location
        # (all occurrences of the quote and of any adjudicated alternate quotes)
        q["spans"] = []
        for ev in q.get("evidence", []):
            locs = []
            cands = [(ev["file"], x) for x in [ev["quote"], *ev.get("alt_quotes", [])]]
            cands += [(a["file"], a["quote"]) for a in ev.get("alt_locations", [])]
            for file, quote in cands:
                doc = _doc(file)
                start = doc.find(quote)
                if start < 0:
                    raise ValueError(f"{q['id']}: quote not found in {file}")
                while start >= 0:
                    locs.append((file, start, start + len(quote)))
                    start = doc.find(quote, start + 1)
            q["spans"].append(locs)
    return [q for q in items if split in (None, q.get("split"))]


def _overlaps(hit: dict, locs: list[tuple[str, int, int]]) -> bool:
    return any(hit["file"] == f and int(hit["start"]) < e and int(hit["end"]) > s for f, s, e in locs)


def score_retrieval(q: dict, hits: list[dict], k: int = 5) -> dict:
    """recall@k: share of gold spans touched by top-k; hit@k: any; mrr@10: 1/rank of first relevant."""
    spans = q["spans"]
    top = hits[:k]
    covered = [any(_overlaps(h, sp) for h in top) for sp in spans]
    rank = next((i + 1 for i, h in enumerate(hits[:10]) if any(_overlaps(h, sp) for sp in spans)), None)
    return {
        "recall@k": sum(covered) / len(spans),
        "hit@k": float(any(covered)),
        "mrr@10": 1 / rank if rank else 0.0,
        "ctx_tokens": sum(int(h.get("tokens", 0)) for h in top),
    }


def score_full(q: dict, hits: list[dict], budget_tokens: int = 1400) -> dict:
    """Retrieval metrics at several depths plus a budget-matched recall (fair across chunk sizes)."""
    out = {f"recall@{k}": score_retrieval(q, hits, k)["recall@k"] for k in (1, 3, 5)}
    r5 = score_retrieval(q, hits, 5)
    out.update({"hit@5": r5["hit@k"], "mrr@10": r5["mrr@10"], "ctx_tokens@5": r5["ctx_tokens"]})
    used, n = 0, 0
    for h in hits:
        if used + int(h.get("tokens", 0)) > budget_tokens:
            break
        used += int(h.get("tokens", 0)); n += 1
    out["recall@budget"] = score_retrieval(q, hits, max(n, 1))["recall@k"]
    return out


def mean(rows: list[dict], key: str) -> float:
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(sum(vals) / len(vals), 3) if vals else 0.0
