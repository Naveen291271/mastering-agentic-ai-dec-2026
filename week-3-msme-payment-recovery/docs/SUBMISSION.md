# DuesPilot: Week 3 project submission

**Mastering Agentic AI · Week 3 · Build your AI agent** · Code track (LangChain + LangGraph) · Naveen Chokkalingam

- GitHub: *(added after push)*
- Demo video (≤ 5 min): *(added after recording)*

---

## 1. Project overview

**One-liner (course framework).** DuesPilot helps the owner of a small Indian manufacturing or services business (a Udyam-registered micro or small enterprise) recover overdue invoices, in a web app. It replaces the weekly 4–6 hours of scanning the Tally ledger, phoning buyers and typing reminders, which still leaves lakhs stuck for over 100 days. On its own, using 8 tools, it checks which invoices the law protects, calculates the statutory interest, chooses the next step for each buyer, and drafts the message with the exact legal citation. It hands off to the owner before anything is sent, and when the facts are unclear. It works when an owner can review and approve a full week of follow-ups for 40 invoices in under 10 minutes, with ≥95% of eligibility and interest decisions correct.

**Problem.**
- About ₹8.1 lakh crore owed to MSMEs is stuck in delayed payments (Economic Survey 2025-26). The average wait is 73 days.
- The MSMED Act 2006 already protects micro and small suppliers:
  - the buyer must pay within the agreed period, at most 45 days (s.15);
  - otherwise it owes compound interest with monthly rests at 3× the RBI Bank Rate (s.16), which it cannot deduct for tax (s.23);
  - under the Income-tax Act 2025 s.37(2)(g), it cannot deduct the purchase itself until it pays.
- Owners rarely use any of this. They fear losing customers, don't know the numbers, and have no time.

**What's new compared to reminder tools** (Tally, Zoho, Swipe, Recordent):
1. An eligibility engine with reasons.
2. Exact statutory interest with a month-by-month breakdown.
3. A per-buyer 5-step escalation strategy chosen by AI *within rules*.
4. Messages grounded in the official law text and checked by a code critic.
5. Memory of promises and replies.
6. An automatic ODR complaint pack.

**Business value / income.** ₹999–2,999 per business per month, or 5–10% of money recovered after escalation. Channel: CA firms that serve many small businesses.

## 2. Agent framework (course template)

| Field | Answer |
|---|---|
| Goal | Turn an overdue ledger into approved, legally grounded follow-ups, and track them until paid |
| Where used | Web app (Streamlit) |
| Steps | Load and validate ledger → eligibility → interest → memory → allowed steps (rules) → strategist (AI) → law lookup (RAG) → writer (AI) → critic (code; 1 rewrite, then a safe template) → **owner approval** → outbox + memory + next follow-up |
| Tools (read) | load_ledger, check_eligibility, calculate_interest, get_buyer_history, search_law |
| Tools (write, need approval) | queue_message (outbox), record_reply/promise, generate_odr_pack |
| Memory | Per run: LangGraph state + SQLite checkpointer (pause and resume). Long-term: SQLite (messages, replies, promises, cases, audit) |
| Never does | Send without approval · threaten · invent numbers or law · chase disputed invoices · give legal advice |
| Human-in-the-loop | Every outgoing message (approve / edit / redraft with feedback / skip); legal notice and ODR pack are drafts for the advocate/CA |
| When things break | Bad rows quarantined with reasons · AI error → retry → fallback model → safe template · Pinecone down or slow → local search · budget stop at $6 |
| Success measure | Eligibility and interest 100% on labelled sets; drafts ≥95% pass the critic + independent judge; 40 invoices reviewed in < 10 min |

## 3. Architecture

See `docs/ARCHITECTURE.md` for the diagram. A deterministic core (rules, interest, ladder) feeds a **LangGraph case agent**, one thread per buyer: strategist → law lookup (Pinecone + reranker, BM25 fallback) → writer → code critic → `interrupt` for owner approval → outbox. Memory is SQLite; models come through OpenRouter (DeepSeek v4.1 Flash, free fallbacks); tracing is LangSmith.

## 4. Datasets used

| Dataset | Type | Size |
|---|---|---|
| Sri Lakshmi Packaging Industries (fictional Chennai box maker) | Synthetic Tally-style ledger: Bills, Receipts, Parties + message and reply history | 12 buyers, 51 invoices, 28 receipts |
| Official law texts | MSMED Act 2006 (Gazette copy), Income-tax Act 2025 s.37, RBI policy (4 Dec 2026, Bank Rate 6.25%), RBI circular on traders, RBI FAQ, PIB note on ODR | 25 citable chunks |
| Eval sets (labelled, synthetic) | Eligibility (60 random + 12 golden), interest (40 + 2), ladder (40), law retrieval (32 + 16 held-out), robustness (10), AI drafts (40) | 252 cases |

## 5. Prompts used during vibe coding

See `docs/PROMPTS_USED.md` (key prompts to Claude Code, in order, plus the agent's own prompts).

## 6. Iterations

See `docs/ITERATIONS.md` (17 iterations) and `docs/BUILD_JOURNAL.md` (the full story). Highlights:
- **Plan v1 → v2** after a 4-expert review: one thread per buyer, rules-bounded strategist, strategic-buyer setting, exact acceptance rules.
- **AI drafts:** silent fallbacks traced to the reasoning model running out of output tokens; fixed.
- **Interest-only buyers** got a "₹0" reminder; the ladder and critic were fixed.
- **Law retrieval 87.5% → 100%:** gate tuned on data, hybrid search, legal query rewriting; a held-out set checks for overfitting.
- **Reliability:** network timeout, rerank cache, idempotent outbox, 3× faster parallel preparation.

## 7. Evaluation results

| Check | Result |
|---|---|
| Production-readiness score (self-review agent, threshold 95) | **99.7 / 100** |
| Automated tests | **54/54** |
| Eligibility & due dates (independent oracle + hand-checked) | **100%** (72/72) |
| Statutory interest (day-by-day oracle ±₹1 + hand calcs) | **100%** (42/42) |
| Escalation ladder (hand-labelled) | **100%** (40/40) |
| Law retrieval: tuned / offline / held-out | **97% / 100% / 81%** |
| Robustness | **100%** (10/10) |
| AI drafts (critic + independent judge) | **100%** (40/40); judge v1 gave 37.5% because it believed s.16 is simple interest; fixed by giving the judge the law text |
| Expert reviews | 55 findings (5 personas + 4 AI reviewers): 47 fixed, 10 accepted |
| Total AI cost (build + all evals) | about $0.10 of the $10 course credit |

Details: `docs/EVALS.md`, `docs/SELF_REVIEW.md`, `docs/REVIEWS.md`.

## 8. Learnings

1. **Let code do maths and law, and let AI do judgement and words.** That split made the agent testable (100% on 114 eligibility/interest cases against an independent oracle) and safe.
2. **Traces beat intuition.** The first "working" run was silently using fallback templates. Only the per-step trace showed it.
3. **Bound the AI with rules.** The strategist can only choose among allowed steps, and only gentler, never harsher. A guard enforces it.
4. **Evaluate the right way.** Use an independent oracle for numbers, a different model as the judge for writing, and a held-out set for anything you tuned.
5. **Human-in-the-loop is a product feature.** "Nothing leaves without your approval" is what makes an owner trust an agent that writes to their biggest customers.
6. **Free-tier limits are real.** Rerank quotas and slow calls need caches, timeouts and fallbacks from day one.
