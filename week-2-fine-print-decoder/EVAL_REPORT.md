# Fine Print Decoder: evaluation report

Golden set: 56 questions (28 dev / 28 test), sha `f76b0e1b49d6`. Settings were chosen on **dev**; numbers below are on **test** unless stated.

## Retrieval ablation (test split)

| Step | Recall@3 | Recall@5 | MRR@10 | Correct refusal (retrieval) | False refusal |
|---|---|---|---|---|---|
| v1 baseline: fixed chunks, dense | 94.7% | 97.4% | 0.904 | 0.0% | 0.0% |
| + semantic chunks (winner) | 89.5% | 94.7% | 0.826 | 0.0% | 0.0% |
| + app filter | 94.7% | 100.0% | 0.853 | 11.1% | 0.0% |
| + rerank | 97.4% | 100.0% | 0.886 | 11.1% | 0.0% |
| v2 final: + safety gate | 97.4% | 100.0% | 0.886 | 66.7% | 0.0% |

**v1 → v2 paired difference on test (95% bootstrap CI, n = 19 answerable questions):**

- recall@3: +0.026 (CI +0.000 … +0.079)  ← not significant
- recall@5: +0.026 (CI +0.000 … +0.079)  ← not significant
- mrr@10: -0.018 (CI -0.140 … +0.123)  ← not significant

Refusal gate threshold (rerank score) tuned on dev: **0.0169** (dev refusal accuracy 0.889).

## Live retrieval latency (caches off, 10 dev questions)

- v1 baseline: fixed chunks, dense: p50 646 ms, max 2952 ms
- v2: p50 1310 ms, max 1679 ms

## Chunking study (dev)

| Strategy | Chunks | Avg tokens | Dense-only R@budget | Dense-only MRR | Full pipeline R@1 | Full pipeline R@3 | Full pipeline MRR |
|---|---|---|---|---|---|---|---|
| A_fixed | 903 | 344.9 | 92.1% | 0.934 | 73.7% | 89.5% | 0.868 |
| C1_struct | 1079 | 253.8 | 92.1% | 0.923 | 73.7% | 92.1% | 0.868 |
| C2_struct_path | 1118 | 256.3 | 97.4% | 0.921 | 68.4% | 92.1% | 0.833 |
| D_semantic | 1157 | 232.7 | 97.4% | 0.965 | 78.9% | 92.1% | 0.895 |

Winner under the full pipeline (rule: dev recall@3, then MRR): **D_semantic**. Differences are about one question (≈5 points on 19 answerable dev questions): the strategies are close.

## Answer quality, end to end (test slice, blind LLM judge)

Primary metric, declared before running: **answer correctness** (answerable: answered + all key facts + faithful ≥ 0.5; unanswerable: refused).

| System | n | Correct | Refusal accuracy | Faithfulness | Has citation | Citations valid | Generation p50 (live) |
|---|---|---|---|---|---|---|---|
| v1 | 17 | 82.4% | 94.1% | 94.1% | 14.3% | 100.0% | 7.1 s (n=17) |
| v2 | 17 | 82.4% | 94.1% | 94.1% | 100.0% | 100.0% | 7.3 s (n=12) |

Only questions graded for both systems count: 17 of 22 (the rest hit busy free judge models; ungraded answers are excluded, not counted as wrong).

v1 → v2 correctness: +0.000 (95% CI -0.176 … +0.176, n = 17).
