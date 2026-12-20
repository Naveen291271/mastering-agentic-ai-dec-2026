"""Chunking study: same retriever (dense only, no filter, top-10), same questions, four chunkers.

Winner is chosen on the DEV split by recall@5; TEST is reported to confirm it generalises.
Run: uv run python -m fpd.chunk_study
"""
from __future__ import annotations

import json

from fpd import config as C
from fpd import metrics as M
from fpd import store
from fpd.chunking import STRATEGIES

METRICS = ("recall@1", "recall@3", "recall@5", "recall@budget", "hit@5", "mrr@10", "ctx_tokens@5")


def run() -> dict:
    golden = [q for q in M.load_golden() if q["answerable"]]
    stats = json.loads((C.EVAL_DIR / "chunk_stats.json").read_text()) if (C.EVAL_DIR / "chunk_stats.json").exists() else {}
    results = {}
    for s in STRATEGIES:
        rows = []
        for q in golden:
            hits = store.search(C.DENSE_INDEX, s, q["question"], top_k=10)
            rows.append({"id": q["id"], "split": q["split"], "type": q["type"], **M.score_full(q, hits)})
        res = {}
        for split in ("dev", "test"):
            r = [x for x in rows if x["split"] == split]
            res[split] = {k: M.mean(r, k) for k in METRICS}
        res["by_type_dev+test"] = {t: M.mean([x for x in rows if x["type"] == t], "recall@budget") for t in sorted({x["type"] for x in rows})}
        res["chunks"] = stats.get(s, {})
        res["rows"] = rows
        results[s] = res
        d, t = res["dev"], res["test"]
        print(f"{s:15} DEV R@1={d['recall@1']:.3f} R@3={d['recall@3']:.3f} R@5={d['recall@5']:.3f} R@budget={d['recall@budget']:.3f} MRR={d['mrr@10']:.3f} ctx={d['ctx_tokens@5']:.0f}"
              f" | TEST R@budget={t['recall@budget']:.3f} MRR={t['mrr@10']:.3f}")
    # Primary: budget-matched recall (fair to small and large chunks); tie-break: MRR, then recall@3.
    winner = max(STRATEGIES, key=lambda s: (results[s]["dev"]["recall@budget"], results[s]["dev"]["mrr@10"], results[s]["dev"]["recall@3"]))
    results["winner"] = winner
    results["golden_sha"] = M.golden_hash()
    (C.EVAL_DIR / "chunk_study.json").write_text(json.dumps(results, indent=2))
    print("Winner (dev recall@budget, then MRR, then recall@3):", winner)
    return results


if __name__ == "__main__":
    run()
