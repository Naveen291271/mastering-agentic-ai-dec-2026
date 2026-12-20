"""Build chunks for every strategy and load them into Pinecone (one namespace each).

  uv run python -m fpd.build_index            # all strategies, dense only (chunking study)
  uv run python -m fpd.build_index --sparse C2_struct_path   # add keyword index for the winner
"""
from __future__ import annotations

import argparse
import json

from fpd import chunking as K
from fpd import config as C
from fpd import store


def build(strategies: list[str]) -> dict:
    store.ensure_index(C.DENSE_INDEX, C.DENSE_MODEL, "cosine", C.DENSE_DIM)
    report = {}
    for s in strategies:
        if s == "D_semantic":
            embed_fn = lambda texts: store.embed_passages(texts, "sentwin")  # noqa: E731
            chunks = K.chunk_all(s, embed_fn=embed_fn)
        else:
            chunks = K.chunk_all(s)
        K.save(chunks, s)
        report[s] = K.stats(chunks)
        assert report[s]["max_wordpiece_est"] < 512, f"{s} has a chunk over the sparse model limit"
        print(s, report[s])
        store.upsert_chunks(C.DENSE_INDEX, s, K.load(s))
    path = C.EVAL_DIR / "chunk_stats.json"
    merged = json.loads(path.read_text()) if path.exists() else {}
    merged.update(report)
    path.write_text(json.dumps(merged, indent=2))
    return report


def build_sparse(strategy: str) -> None:
    store.ensure_index(C.SPARSE_INDEX, C.SPARSE_MODEL, "dotproduct")
    store.upsert_chunks(C.SPARSE_INDEX, strategy, K.load(strategy))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sparse", help="strategy to load into the sparse (keyword) index")
    ap.add_argument("--only", nargs="*", default=K.STRATEGIES)
    a = ap.parse_args()
    if a.sparse:
        build_sparse(a.sparse)
    else:
        build(a.only)
