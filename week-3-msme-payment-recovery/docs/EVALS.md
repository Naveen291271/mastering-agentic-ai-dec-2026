# DuesPilot: evaluation report

*Generated 2026-12-26 19:46 · 83s · AI spend so far $0.0696*

All datasets are synthetic, labelled, and stored in `evals/datasets/`. Re-run: `uv run python -m evals.run_evals`.

## How to read this

- **Eligibility, interest, ladder** are graded against labels that do **not** come from the production code: an independently written oracle (different algorithm), hand calculations, and a hand-labelled policy table.
- **Law retrieval** thresholds were tuned on `rag.json`, so the **held-out** set (`rag_holdout.json`, 16 new questions, never used for tuning) is the honest out-of-sample number. Its misses are kept as-is and listed below.
- **Message drafts**: each AI draft must pass the code critic **and** an independent judge from a different model family (Claude Haiku 5.5 judging DeepSeek). Judge v1 (GPT-5 nano, numbers only) wrongly failed correct drafts (it believed s.16 is simple interest); v2 sees the same law text and step rules as the writer. Run 1 with judge v1 is kept in `evals/results/run1_judge_v1.json` (37.5%).

| Suite | Result | Target | Status |
|---|---|---|---|
| Eligibility & due dates | **72/72 (100%)** | 100% | ✅ |
| Statutory interest (±₹1 vs independent day-by-day oracle + hand calcs) | **42/42 (100%)** | 100% | ✅ |
| Escalation ladder (hand-labelled policy cases) | **40/40 (100%)** | 95% | ✅ |
| Law retrieval (Pinecone + rerank) | **31/32 (97%)** | 90% | ✅ |
| Law retrieval (offline BM25 fallback) | **32/32 (100%)** | 90% | ✅ |
| Law retrieval HELD-OUT, never tuned on (Pinecone + rerank) | **13/16 (81%)** | 90% | ❌ |
| Robustness & error handling | **10/10 (100%)** | 100% | ✅ |
| Message drafts (AI writer → code critic → independent AI judge) | **40/40 (100%)** | 95% | ✅ |

## Eligibility & due dates

- Failures: 0

## Statutory interest (±₹1 vs independent day-by-day oracle + hand calcs)

- Failures: 0

## Escalation ladder (hand-labelled policy cases)

- Failures: 0

## Law retrieval (Pinecone + rerank)

- **recall at 4**: 96%
- **refusal**: 100%
- Failures: 1
  - `{"q": "Does a late-paying buyer lose its income tax deduction for the purchase?", "ok": false, "expect": ["37(2)", "37(2)(g)"], "top": ["MSMED Act 2006, s.22", "MSMED Act 2006, s.2(b)", "RBI FAQs on MSMEs (delayed payments)", "MSMED Act 2006, s.15"], "found": true, "best": 0.005}`

## Law retrieval (offline BM25 fallback)

- **recall at 4**: 100%
- **refusal**: 100%
- Failures: 0

## Law retrieval HELD-OUT, never tuned on (Pinecone + rerank)

- **recall at 4**: 75%
- **refusal**: 100%
- Failures: 3
  - `{"q": "My customer is 3 months late. How much extra can I legally ask for?", "ok": false, "expect": ["s.16"], "top": [], "found": false, "best": 0.0}`
  - `{"q": "Is the delayed payment interest tax deductible for the buyer?", "ok": false, "expect": ["s.23"], "top": ["RBI FAQs on MSMEs (delayed payments)", "MSMED Act 2006, s.16", "MSMED Act 2006, s.22", "PIB (Ministry of MSME), 25 Aug 2026"], "found": true, "best": 0.045}`
  - `{"q": "Does the MSMED Act protect wholesale traders against late payment?", "ok": false, "expect": ["RBI circular"], "top": ["MSMED Act 2006, s.16", "RBI FAQs on MSMEs (delayed payments)", "MSMED Act 2006, s.15", "MSMED Act 2006, s.2(b)"], "found": true, "best": 0.085}`

## Robustness & error handling

- Failures: 0

## Message drafts (AI writer → code critic → independent AI judge)

- **critic first try**: 100%
- **critic final**: 100%
- **judge pass ai drafts**: 100%
- **template fallbacks**: 0
- Failures: 0
