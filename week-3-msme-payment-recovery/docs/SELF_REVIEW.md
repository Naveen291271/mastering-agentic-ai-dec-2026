# DuesPilot: self-review (production-readiness gate)

*Run 2026-12-27 00:02 · 22s · threshold 95*

## Score: **99.7 / 100** ✅ PASS

| Component | Weight | Score | Points | Evidence |
|---|---|---|---|---|
| tests | 15 | 100% | 15.0 | 68 passed, 0 failed · total coverage 81% · core modules {'rules': 99, 'interest': 98, 'ladder': 96, 'agent/critic': 88, 'ledger': 90, 'agent/templates': 95} |
| coverage | 10 | 100% | 10.0 | core modules (rules, interest, ladder, critic, ledger, templates) vs 90% target |
| lint | 5 | 100% | 5.0 | 0 lint findings |
| secrets | 5 | 100% | 5.0 | no secrets in files; .env is gitignored |
| det evals | 15 | 100% | 15.0 | Eligibility & due dates: 100% · Statutory interest: 100% · Escalation ladder: 100% |
| rag evals | 10 | 97% | 9.7 | Law retrieval (Pinecone + rerank): 97% · Law retrieval (offline BM25 fallback): 100% · Law retrieval HELD-OUT, never tuned on (Pinecone + rerank): 81% |
| robustness | 5 | 100% | 5.0 | 10/10 |
| ai drafts | 15 | 100% | 15.0 | 100% (40/40); critic first try 100%; judge pass 100%; template fallbacks 0 |
| ui smoke | 10 | 100% | 10.0 | 11 UI checks passed, 0 failed (all 8 pages, seeded workspace, full run → approve → follow-ups flow) |
| docs | 5 | 100% | 5.0 | 8/8 docs complete |
| reviews | 5 | 100% | 5.0 | 80 findings triaged · open: 0 high, 0 medium |

## What to improve

- **rag_evals**: Law retrieval (Pinecone + rerank): 97% · Law retrieval (offline BM25 fallback): 100% · Law retrieval HELD-OUT, never tuned on (Pinecone + rerank): 81%
