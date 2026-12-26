# Iterations: what changed and why

Each row is one real iteration: what we saw, the evidence, and the change. The full story, with plain-English definitions, is in `BUILD_JOURNAL.md`.

| # | Area | v1 (what we tried) | Evidence it wasn't good enough | v2 / v3 (change) | Result |
|---|---|---|---|---|---|
| 1 | Idea | First ideas: Fine Print Watchdog, Instagram content agent | Asked for more certainty of money | Market + past-cohort research → 5 candidates → MSME Payment Recovery | Clear pain: ₹8.1 lakh crore stuck |
| 2 | Plan | Parallel fan-out per buyer with a pause inside | Expert review: fragile pauses, hard to show in a UI | One LangGraph thread per buyer, rules-bounded strategist | Restart-safe approvals (tested) |
| 3 | Law source | dcmsme.gov.in copy | Blocked by the office network (untrusted certificate); we did not bypass it | Same Gazette text from the Delhi Industries Dept | Official, clean text |
| 4 | Law parsing | Header-cleaning regex | Silently deleted most of Section 2 | Line-limited cleaning | s.2 definitions restored |
| 5 | Law parsing | Clause splitter by letter | "(i) the day of acceptance" was split as clause (i) | Clauses read in alphabetical order | s.2(b) has its full Explanation |
| 6 | AI writer | Default model settings | Most drafts fell back to the template (`LengthFinishReasonError`) | Reasoning effort low and hidden; bigger output limit | AI drafts pass the critic on the first try |
| 7 | Ladder | Interest-only buyers treated as overdue | "Friendly reminder" for ₹0 outstanding | Interest-only starts at the claim letter; critic blocks an empty reminder | Correct letter for Madurai Sweets |
| 8 | Templates | Paid-late lines said "₹0 outstanding" | Confusing to the buyer | "paid on …, N days late; interest ₹…" | Clear claim |
| 9 | ODR pack | PDF writer | Crash: "not enough horizontal space" | Cursor reset per line; pack built before recording | Pack generated and tested |
| 10 | Retrieval | Gate 0.05 | Eval 87.5%: real questions refused (scores 0.012–0.035) | Gate tuned on data to 0.010 + on-topic check | 31/32 |
| 11 | Retrieval | Bare text embedded | "Who decides disputes?" missed s.18 | Embed citation + heading + text; max 1 chunk per citation | Statute ranks next to guidance |
| 12 | Retrieval | Meaning search only | "File a case" never reached s.18 | Hybrid candidates + legal query rewriting (only for on-topic questions; one GSTR-3B false match fixed) | 32/32 tuned set |
| 13 | Offline fallback | BM25 normalised to 1.0 | The gate never refused (65.6%) | Absolute score + plain-English → legal-term expansion + on-topic requirement | 32/32 |
| 14 | Overfitting check | One RAG set | Thresholds tuned on it | 16-question **held-out** set reported separately | See EVALS.md |
| 15 | Reliability | No network timeout | A hung Pinecone call froze the eval | 25-second timeout, then fallback | No freezes |
| 16 | Speed | Buyers prepared one by one | About 25 seconds × 8 buyers | 3 in parallel (thread-safe checkpointer) | About 3× faster |
| 17 | Safety | Buyer replies in prompts | Prompt-injection risk | Quoted as untrusted + critic + human approval | Defence in depth |
| 18 | Reranker quota | One reranker (`bge-reranker-v2-m3`) | The free monthly limit (500) ran out; each query retried 4× | Fallback chain (`pinecone-rerank-v0` first, gate re-tuned: real ≥ 0.0026, off-topic ≤ 0.0003 → gate 0.0005), no retry on quota errors, disk cache | Clean separation; no wasted calls |
