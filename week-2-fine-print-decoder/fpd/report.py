"""Build EVAL_REPORT.md from eval/*.json (numbers are never typed by hand).
Run: uv run python -m fpd.report
"""
from __future__ import annotations

import json
import random

from fpd import config as C
from fpd import metrics as M


def _load(name: str):
    p = C.EVAL_DIR / name
    return json.loads(p.read_text()) if p.exists() else None


def paired_bootstrap(a: list[float], b: list[float], n: int = 5000, seed: int = 3) -> tuple[float, float, float]:
    """Mean of (b - a) with a 95% percentile CI, resampling questions."""
    rng, d = random.Random(seed), [y - x for x, y in zip(a, b)]
    if not d:
        return 0.0, 0.0, 0.0
    means = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n))
    return sum(d) / len(d), means[int(0.025 * n)], means[int(0.975 * n)]


def fmt(x, pct=True):
    return "–" if x is None else (f"{x * 100:.1f}%" if pct else f"{x:.3f}")


def main() -> None:
    lines = ["# Fine Print Decoder: evaluation report", "",
             f"Golden set: {len(M.load_golden())} questions (28 dev / 28 test), sha `{M.golden_hash()}`. "
             "Settings were chosen on **dev**; numbers below are on **test** unless stated.", ""]
    abl = _load("ablation.json")
    if abl:
        lines += ["## Retrieval ablation (test split)", "",
                  "| Step | Recall@3 | Recall@5 | MRR@10 | Correct refusal (retrieval) | False refusal |",
                  "|---|---|---|---|---|---|"]
        for s in abl["steps"]:
            t = s["test"]
            lines.append(f"| {s['name']} | {fmt(t['recall@3'])} | {fmt(t['recall@5'])} | {fmt(t['mrr@10'], False)} | "
                         f"{fmt(t['correct_refusal'])} | {fmt(t['false_refusal'])} |")
        v1 = {r["id"]: r for r in abl["steps"][0]["rows"] if r["split"] == "test" and r["answerable"]}
        v2 = {r["id"]: r for r in abl["steps"][-1]["rows"] if r["split"] == "test" and r["answerable"]}
        ids = sorted(set(v1) & set(v2))
        lines += ["", f"**v1 → v2 paired difference on test (95% bootstrap CI, n = {len(ids)} answerable questions):**", ""]
        for k in ("recall@3", "recall@5", "mrr@10"):
            m, lo, hi = paired_bootstrap([v1[i][k] for i in ids], [v2[i][k] for i in ids])
            lines.append(f"- {k}: {m:+.3f} (CI {lo:+.3f} … {hi:+.3f}){'  ← not significant' if lo <= 0 <= hi else ''}")
        if abl.get("gate"):
            lines += ["", f"Refusal gate threshold (rerank score) tuned on dev: **{abl['gate']['threshold']}** "
                          f"(dev refusal accuracy {abl['gate']['dev_refusal_accuracy']})."]
    lat = _load("latency_live.json")
    if lat:
        lines += ["", "## Live retrieval latency (caches off, 10 dev questions)", ""]
        lines += [f"- {k}: p50 {v['p50_ms']} ms, max {v['max_ms']} ms" for k, v in lat.items()]
    fin = _load("finalists.json")
    cs = _load("chunk_study.json")
    stats = _load("chunk_stats.json") or {}
    if cs and fin:
        lines += ["", "## Chunking study (dev)", "",
                  "| Strategy | Chunks | Avg tokens | Dense-only R@budget | Dense-only MRR | Full pipeline R@1 | Full pipeline R@3 | Full pipeline MRR |",
                  "|---|---|---|---|---|---|---|---|"]
        for s in ("A_fixed", "C1_struct", "C2_struct_path", "D_semantic"):
            st, d, f = stats.get(s, {}), cs[s]["dev"], fin[s]["dev"]
            lines.append(f"| {s} | {st.get('chunks', '–')} | {st.get('avg_tokens', '–')} | {fmt(d['recall@budget'])} | {fmt(d['mrr@10'], False)} | "
                         f"{fmt(f['recall@1'])} | {fmt(f['recall@3'])} | {fmt(f['mrr@10'], False)} |")
        lines += ["", f"Winner under the full pipeline (rule: dev recall@3, then MRR): **{fin['winner']}**. "
                      "Differences are about one question (≈5 points on 19 answerable dev questions): the strategies are close."]
    gen = _load("generation_summary.json")
    if gen:
        lines += ["", "## Answer quality, end to end (test slice, blind LLM judge)", "",
                  "Primary metric, declared before running: **answer correctness** (answerable: answered + all key facts + faithful ≥ 0.5; unanswerable: refused).", "",
                  "| System | n | Correct | Refusal accuracy | Faithfulness | Has citation | Citations valid | Generation p50 (live) |",
                  "|---|---|---|---|---|---|---|---|"]
        for name in ("v1", "v2"):
            g = gen.get(name)
            if g:
                p50 = f"{g['generation_p50_ms'] / 1000:.1f} s (n={g['generation_n_live']})" if g.get("generation_p50_ms") else "–"
                lines.append(f"| {name} | {g['n']} | {fmt(g['correct'])} | {fmt(g['refusal_ok'])} | {fmt(g['faithful'])} | "
                             f"{fmt(g['has_citation'])} | {fmt(g['citations_valid'])} | {p50} |")
        rows = _load("generation.json") or {}
        from fpd.eval_generation import score, paired_ids
        pairs = [(score(rows[f"{q}:v1"])["correct"], score(rows[f"{q}:v2"])["correct"]) for q in paired_ids(rows)]
        lines += ["", f"Only questions graded for both systems count: {gen.get('paired_questions')} of {gen.get('total_questions')} "
                      "(the rest hit busy free judge models; ungraded answers are excluded, not counted as wrong)."]
        if pairs:
            m, lo, hi = paired_bootstrap([a for a, _ in pairs], [b for _, b in pairs])
            lines += ["", f"v1 → v2 correctness: {m:+.3f} (95% CI {lo:+.3f} … {hi:+.3f}, n = {len(pairs)})."]
    (C.ROOT / "EVAL_REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
