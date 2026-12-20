"""Retrieval evaluation: finalist chunkers under the full pipeline, ablation ladder, refusal-gate tuning.

  uv run python -m fpd.eval_retrieval finalists      # pick the chunker (dev only)
  uv run python -m fpd.eval_retrieval ablation NS    # ladder on dev+test for namespace NS
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace

from fpd import config as C
from fpd import metrics as M
from fpd.retriever import ABLATION, RetrievalConfig, retrieve

RET_KEYS = ("recall@1", "recall@3", "recall@5", "hit@5", "mrr@10", "ctx_tokens@5")


def run_config(cfg: RetrievalConfig, golden: list[dict]) -> list[dict]:
    rows = []
    for q in golden:
        r = retrieve(q["question"], cfg)
        row = {"id": q["id"], "split": q["split"], "type": q["type"], "answerable": q["answerable"],
               "refused": r.refused, "reason": r.reason, "latency_ms": r.latency_ms,
               "best_rerank": r.trace.get("best_rerank"), "apps": r.apps, "cache_hit": r.trace.get("cache_hit", False),
               "top": [{"id": h["id"], "app": h["app"], "section": h["section"], "start": h["start"], "end": h["end"],
                        "score": round(h.get("rerank_score") or h.get("rrf") or h.get("score") or 0, 4)} for h in r.hits]}
        if q["answerable"]:
            hits = [] if r.refused else r.hits
            row.update(M.score_full(q, hits))
        rows.append(row)
    return rows


def summarize(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["answerable"]]
    una = [r for r in rows if not r["answerable"]]
    out = {k: M.mean(ans, k) for k in RET_KEYS}
    out["correct_refusal"] = round(sum(r["refused"] for r in una) / len(una), 3) if una else None
    out["false_refusal"] = round(sum(r["refused"] for r in ans) / len(ans), 3) if ans else None
    lat = sorted(r["latency_ms"] for r in rows if not r.get("cache_hit"))
    out["retrieval_p50_ms"] = lat[len(lat) // 2] if lat else None   # cache hits excluded
    out["n"] = len(rows)
    return out


def tune_threshold(rows: list[dict]) -> tuple[float, dict]:
    """Choose the rerank-score threshold on DEV that maximises refusal accuracy
    (refuse unanswerables, answer answerables). Ties → lowest threshold (fewer false refusals)."""
    def acc(t):
        ok = sum((r["best_rerank"] or 0) < t if not r["answerable"] else (r["best_rerank"] or 0) >= t
                 for r in rows if not r["reason"].startswith("not_in_corpus"))
        n = sum(1 for r in rows if not r["reason"].startswith("not_in_corpus"))
        return ok / max(n, 1)
    grid = sorted({0.0} | {round(r["best_rerank"] + 1e-4, 4) for r in rows if r["best_rerank"] is not None})
    best = max(grid, key=lambda t: (acc(t), -t))
    return best, {"threshold": best, "dev_refusal_accuracy": round(acc(best), 3),
                  "scores": sorted([(r["id"], r["answerable"], r["best_rerank"]) for r in rows], key=lambda x: x[2] or 0)}


def finalists() -> None:
    dev = [q for q in M.load_golden("dev") if q["answerable"]]     # recall needs answerable Qs only (saves rerank quota)
    out = {}
    for ns in ("A_fixed", "C1_struct", "C2_struct_path", "D_semantic"):
        cfg = RetrievalConfig(namespace=ns, gate=False, name=f"full:{ns}")
        rows = run_config(cfg, dev)
        out[ns] = {"dev": summarize(rows), "rows": rows}
        s = out[ns]["dev"]
        print(f"{ns:15} R@1={s['recall@1']:.3f} R@3={s['recall@3']:.3f} R@5={s['recall@5']:.3f} MRR={s['mrr@10']:.3f} ctx={s['ctx_tokens@5']:.0f}")
    win = max(out, key=lambda k: (out[k]["dev"]["recall@3"], out[k]["dev"]["mrr@10"], out[k]["dev"]["recall@5"]))
    out["winner"] = win
    out["golden_sha"] = M.golden_hash()
    (C.EVAL_DIR / "finalists.json").write_text(json.dumps(out, indent=2))
    print("Winner under full pipeline (dev R@3, then MRR):", win)


def ablation(ns: str) -> None:
    golden = M.load_golden()
    out = {"namespace": ns, "steps": [], "golden_sha": M.golden_hash()}
    from fpd import store
    has_sparse = store.namespace_count(C.SPARSE_INDEX, ns) > 0
    for cfg in ABLATION:
        if cfg.hybrid and not has_sparse:
            continue                                  # keyword experiment only where a sparse namespace exists
        if not cfg.name.startswith("v1"):
            cfg = replace(cfg, namespace=ns)
        if cfg.gate:        # tune gate on dev using the (cached) rerank scores of the previous step
            dev_rows = [r for r in out["steps"][-1]["rows"] if r["split"] == "dev"]
            thr, info = tune_threshold(dev_rows)
            out["gate"] = info
            cfg = replace(cfg, min_score=max(thr, C.RERANK_MIN_SCORE))
        rows = run_config(cfg, golden)
        step = {"name": cfg.name, "dev": summarize([r for r in rows if r["split"] == "dev"]),
                "test": summarize([r for r in rows if r["split"] == "test"]), "rows": rows}
        out["steps"].append(step)
        t = step["test"]
        print(f"{cfg.name:34} TEST R@3={t['recall@3']:.3f} R@5={t['recall@5']:.3f} MRR={t['mrr@10']:.3f} "
              f"refuse✓={t['correct_refusal']} falseRefuse={t['false_refusal']} p50={t['retrieval_p50_ms']}ms")
    (C.EVAL_DIR / "ablation.json").write_text(json.dumps(out, indent=2))
    if "gate" in out:
        print("Tuned refusal threshold:", out["gate"]["threshold"], "dev acc", out["gate"]["dev_refusal_accuracy"])


def live_latency(n: int = 10) -> None:
    """Retrieval latency with caches OFF (real Pinecone search + rerank), v1 vs v2 configs."""
    qs = [q for q in M.load_golden("dev") if q["answerable"]][:n]
    out = {}
    for cfg in (ABLATION[0], RetrievalConfig(use_cache=False, name="v2")):
        ms = sorted(retrieve(q["question"], cfg).latency_ms for q in qs)
        out[cfg.name] = {"p50_ms": ms[len(ms) // 2], "max_ms": ms[-1], "n": len(ms), "golden_sha": M.golden_hash()}
        print(cfg.name, out[cfg.name])
    (C.EVAL_DIR / "latency_live.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    {"finalists": lambda: finalists(), "ablation": lambda: ablation(sys.argv[2]),
     "latency": lambda: live_latency()}[sys.argv[1]]()
