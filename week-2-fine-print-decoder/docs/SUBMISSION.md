# Fine Print Decoder: Week 2 project documentation

**Track:** Code (LangChain + LangGraph) · **Use case:** bring-your-own · **Add-on:** chatbot UI (Streamlit)

## One-liner

My RAG app helps everyday app users answer "what did I agree to?" questions from the Terms of Service and Privacy Policies of 15 popular apps (30 documents, Open Terms Archive) in a chat web app, with ≥ 90% faithfulness, an explicit "not found" answer when the documents are silent, and a 10-second answer ceiling.

## Framework

| Field | Decision |
|---|---|
| Use case | Users ask plain questions ("Can Instagram use my photos in ads?", "Which of these lets me delete my data?") in a Streamlit chat; answers cite the exact clause. |
| Corpus | 30 English documents: Terms + Privacy for Instagram, WhatsApp, Telegram, Netflix, Spotify, Amazon, YouTube, TikTok, Snapchat, X, LinkedIn, Zoom, Reddit, Discord, Pinterest. 1.33 M characters after cleaning. Source of truth: each company; copies from Open Terms Archive (ODC-By). |
| Ingestion + cleaning | Download from the archive's GitHub repo; quality gate rejects short files, login walls and non-English text (caught Airbnb's login page and French Facebook files, replaced). Cleaning unifies 4 heading styles, strips links/images/escapes/junk lines (−12% characters). |
| Ingestion + freshness | Each document keeps its archive "last changed" date, shown next to every source. Refresh = rerun `fpd.ingest` + `fpd.build_index` (idempotent, content-hashed); suggested cadence monthly. |
| Chunking + embedding | 4 strategies tested (fixed, structure, structure + path, semantic). Winner: **semantic** (new chunk where meaning shifts; ≤ 350 tokens, 50 overlap) → 1,157 chunks, avg 233 tokens. Embedding: Pinecone-hosted `llama-text-embed-v2`, 1,024-d, cosine; 350 tokens sits well inside its 2,048-token input. |
| Retrieve | Pinecone serverless index `fpd-dense`, namespace `D_semantic`. App detected from the question → metadata filter → dense top-20 → `bge-reranker-v2-m3` → top-5 to the LLM. Gate: refuse if best rerank score < 0.0169 (tuned on dev) or the app isn't in the collection. Hybrid (sparse + RRF) was built and measured: no gain with a reranker, so dropped. |
| Generate | LangGraph: retrieve → gate → generate or refuse. LangChain `ChatOpenAI` → OpenRouter free model (NVIDIA Nemotron 3 Ultra; 4 free fallbacks), temperature 0, cited, ≤ 120 words. |

## Datasets used

- **Corpus:** Open Terms Archive, `OpenTermsArchive/contrib-versions` (ODC-By 1.0, attribution in README).
- **Golden test set:** 56 questions written by an independent agent (never saw code or chunks): 24 single-app, 6 compare, 4 exact-term, 4 ambiguous, 18 unanswerable (incl. 14 near-misses). Evidence stored as exact character spans. Split 28 dev / 28 test, blind pooled relabelling, frozen (sha `f76b0e1b49d6`).

## Prompts

**v1 (baseline):**
> Answer the user's question using the context below. If the context does not contain the answer, say: "I couldn't find this in the documents."

**v2 (final):**
> You are Fine Print Decoder. You explain what apps' Terms of Service and Privacy Policies say, in plain English, for everyday users.
> Use ONLY the numbered passages provided. Rules:
> 1. If the passages do not state the answer to the specific question, reply with exactly: "I couldn't find this in the documents." You may add one sentence on what the passages do say about a closely related point, with its citation. Never guess or use outside knowledge.
> 2. Cite every factual sentence with the passage number in square brackets, e.g. [2]. Only cite passages that support the sentence.
> 3. Start with the direct answer (Yes / No / It depends / the fact), then 1-3 short sentences of explanation. Under 120 words.
> 4. If the question compares apps, answer for each app separately, one short line each.
> 5. Quote at most one short key phrase. Do not give legal advice.

**Judge (blind, never the model that wrote the answer):** scores refused / faithful (1, 0.5, 0) / key facts found per item, using shuffled anonymous ids.

## Iterations (v1 → v2), measured on the test split

| Step | Recall@3 | Recall@5 | MRR | Correct refusal | False refusal |
|---|---|---|---|---|---|
| v1: fixed chunks, dense | 94.7% | 97.4% | 0.904 | 0% | 0% |
| + semantic chunks | 89.5% | 94.7% | 0.826 | 0% | 0% |
| + app filter | 94.7% | 100% | 0.853 | 11.1% | 0% |
| + rerank | 97.4% | 100% | 0.886 | 11.1% | 0% |
| **v2: + safety gate** | **97.4%** | **100%** | **0.886** | **66.7%** | **0%** |

- Retrieval gains are small and not statistically significant (paired bootstrap, n = 19): v1 already found the evidence 97% of the time. At the retrieval stage, the gate refuses 67% of unanswerable questions before the LLM is called (v1: 0%), with no false refusals.
- Latency: retrieval p50 0.65 s (v1) vs 1.31 s (v2); answer writing on free models p50 ≈ 7.3 s for both. End to end, the median answer (~8.6 s) meets the 10 s ceiling, but congested free models pushed the slowest to ~20 s. A paid or dedicated model endpoint would fix the tail.

**Answer quality (end to end, blind AI judge, 22 test questions × 2 systems):**

Scored on the 17 questions graded for both systems (the other 5 hit busy free judge models and are excluded, not counted as wrong).

| System | Correct | Refusal accuracy | Faithfulness | Answers with citations | Generation p50 |
|---|---|---|---|---|---|
| v1 | 82.4% | 94.1% | 94.1% | 14% | 7.1 s |
| v2 | 82.4% | 94.1% | 94.1% | **100%** | 7.3 s |

- **Faithfulness 94% for both: meets the ≥ 90% target.**
- **End-to-end correctness is an exact tie.** Once v1's prompt was told how to refuse, its model also declined the trick questions, so the end-to-end refusal rates match too.
- **v2's real gains:** every answer is cited (100% vs 14%), and 5 of 9 trick questions are refused **before any LLM call**, which saves the daily quota, removes the chance of a made-up answer and replies instantly.
- **Bug found and fixed during evaluation:** free "thinking" models spent their output allowance reasoning, so some answers were cut off mid-sentence (in both versions). Raising the limit to 1,500 tokens and asking for brief reasoning fixed it; the re-run answers were complete and fully correct.
- **Remaining misses:** two answers left out one key fact (both versions missed the same ones), and one "unanswerable" label is debatable (v2 answered it from a real clause).

## Learnings

1. **Measure chunking under the real pipeline.** Dense-only, the four chunkers tied; with filter + rerank, semantic chunks ranked the right clause first most often.
2. **The "I don't know" path needs its own design.** A tuned reranker-score gate plus an unknown-app check refuses 67% of trick questions before any LLM call, without blocking real questions. A clear refusal instruction in the prompt matters just as much: with it, even the baseline's model declined trick questions.
3. **Hybrid search isn't automatically better.** With a reranker it added nothing here, so it was removed to keep the system simple and fast.
4. **Evaluation can leak.** Editing labels after seeing v2's misses inflated v2; fixed with blind pooled relabelling and a frozen, fingerprinted test set.
5. **Free tiers shape engineering.** 50 free requests/day forced caching, a gate before the LLM, batched judging and model fallbacks.
6. **Library helpers need checking.** LangChain's splitter returned wrong positions for 96 chunks; replaced with an exact span packer (0 mismatches, unit-tested).
7. **Report what the numbers say, not what you hoped.** End to end, v2 ties v1 on correctness; its value is citations, cheaper and safer refusals, and transparency.

## How AI coding tools were used

Claude Code planned the build, wrote the code, ran the experiments, and acted as its own reviewer: two independent reviewer agents audited the plan (12 findings) and the code + evaluation (15 findings), and every finding was fixed and logged. I set the goals, constraints (free tiers only), and approved each stage.

## Links

- GitHub: https://github.com/Naveen291271/mastering-agentic-ai-dec-2026/tree/main/week-2-fine-print-decoder
- Demo video: https://drive.google.com/file/d/1o11BWcIPPUG-R89Ic4Dke-a_gDTE7-69/view?usp=sharing
