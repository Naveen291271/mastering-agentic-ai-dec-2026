# Fine Print Decoder: build plan (v1, after independent review)

**One-liner:** My RAG app helps everyday app users answer "what did I agree to?" questions from the Terms of Service and Privacy Policies of 15 popular apps in a Streamlit chat, with ≥ 85% faithfulness (LLM-judged, hand-spot-checked) and ≥ 90% correct refusals, under 8 s p50.

## Review changes adopted (12 findings → decisions)
| # | Finding | Decision |
|---|---|---|
| 1 | Faithfulness promised but not measured | Batched LLM-judge on cached answers (5 answers/call) + hand spot-check of 10 verdicts |
| 2 | Doc-level labels can't separate chunkers | Gold **evidence spans** (verbatim text → char offsets in clean docs). Chunk metadata keeps `start`/`end`. Relevant = overlaps a gold span. Primary: **span recall@5**, MRR@10 |
| 3 | 20 Qs too few / author bias | **40 retrieval Qs**, user-language phrasing, incl. cross-app, ambiguous, near-miss unanswerable. **Dev/test split** (choose settings on dev, report on test). Generation eval on 16-Q subset |
| 4 | OpenRouter ≈50 req/day | Refusal gate **before** the LLM (rerank score threshold); disk cache (model+prompt hash); pinned model, temp 0, log model used; app degrades to "showing clauses only" |
| 5 | Rerank quota ≈500/month | Rerank cache (query + candidate ids); chunk study runs **without** rerank; idempotent indexing (deterministic ids) |
| 6 | Chunk study confounded | Every strategy gets the same `App › Doc` prefix; heading path tested as its own variable; report avg tokens/chunk; dense-only, same k, same Qs |
| 7 | v1→v2 bundles changes | **Ablation ladder**: dense → +app filter → +hybrid RRF → +rerank → +refusal gate. Retrieval latency separate from LLM latency |
| 8 | App detection fragile | Alias table + doc-type hint; unknown-app → explicit refusal; compare Qs → per-app retrieval then merge |
| 9 | Token cap tokenizer mismatch | Cap 350 tiktoken tokens incl. prefix; build-time check that est. WordPiece length (words×1.4) < 512 |
| 10 | Not mapped to deliverables / Track 2 | LangChain splitters + ChatOpenAI→OpenRouter + **LangGraph** (retrieve → gate → generate/refuse). Submission doc + video storyboard |
| 11 | Production basics | Typed config, `.env.example`, `.gitignore`, `truststore` behind env flag, pinned requirements, pytest (offline), retries/timeouts, query trace log, OTA licence attribution, README |
| 12 | Over-engineering | Drop strategy B; sparse index only for the winner; timebox self-review |

## Corpus fix found during ingest
Airbnb Privacy Policy in the archive is a login-wall capture (4 KB of country codes) → **replaced Airbnb with Pinterest**. Ingest now has a quality gate (min size + login-wall markers).

## Chunking candidates (dense-only study)
- **A. Fixed**: 350-token windows, 50 overlap (TokenTextSplitter)
- **C1. Structure**: setext→ATX heading normalisation → MarkdownHeaderTextSplitter → Recursive split ≤ 350 tokens, 50 overlap
- **C2. Structure + heading path in text**: C1 + "App › Doc › Section › Subsection" prepended
- **D. Semantic**: SemanticChunker-style breakpoints on sentence embeddings (95th-pct distance), capped at 350 tokens

## Pipeline
ingest → clean (+offset map) → chunk → index (dense `fpd-dense` 1024-d cosine; sparse `fpd-sparse` dotproduct) → retrieve (filter → dense+sparse → RRF k=60 → bge rerank → gate) → generate (grounded, cited) → Streamlit app.

## Deliverables
Code on GitHub · README (setup, reproduce eval, limits) · `docs/SUBMISSION.md` (Google Doc draft) · eval report (v1 vs v2, ablation, failure analysis) · video storyboard · process artifact in `study-artifacts/week-2/`.
