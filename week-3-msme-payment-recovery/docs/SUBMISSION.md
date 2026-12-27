# DuesPilot: Week 3 project submission

**Mastering Agentic AI · Week 3 · Build your AI agent** · Code track (LangChain + LangGraph) · Naveen Chokkalingam

- **GitHub:** https://github.com/Naveen291271/mastering-agentic-ai-dec-2026/tree/main/week-3-msme-payment-recovery
- **Demo video (4 min 20 s):** https://drive.google.com/file/d/1qPyr9hyGxZfuD0Y3o43irI6OP52rMlPm/view?usp=sharing
- **Run it:** `uv sync && uv run streamlit run app/app.py` (opens on a demo business mid-week; no AI keys needed to explore)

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
7. A complete workflow after approval: reminders delivered as email + PDF letter, legal notices reviewed and signed on an advocate's desk (checklist, notice number, registered post), ODR cases tracked to filing, buyer replies logged until paid.
8. "Ask the law": every answer cites the section and opens the exact page of the official Gazette PDF, with the passage highlighted.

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

See `docs/ARCHITECTURE.md` for the diagram (renders on GitHub). A deterministic core (rules, interest, ladder) feeds a **LangGraph case agent**, one thread per buyer: strategist → law lookup (Pinecone + reranker, BM25 fallback) → writer → code critic → `interrupt` for owner approval → outbox. Memory is SQLite; models come through OpenRouter (DeepSeek v4.1 Flash, free fallbacks); tracing is LangSmith.

**After approval** (`duespilot/workflow.py`, `duespilot/delivery.py`):
- steps 1–3 are delivered to a local mailbox as a real `.eml` with the PDF letter attached;
- step 4 goes to the advocate's review desk, then is delivered;
- step 5 builds the ODR filing pack, which is marked filed with the portal reference.

Replies (paid / promised / part-paid / disputed) move each item to the next queue and update the dashboard.

**Product UI** (Streamlit):
- left navigation; Home (what needs you today); Approvals inbox (AI letter on letterhead, escalation tracker, "why this step", 4 safety checks, one-click approve / edit / rewrite-with-AI); Follow-ups board; Buyers; Invoices; Ask the law with a source drawer; Activity; Settings;
- notification bell, and a light/dark theme.

## 4. Datasets used

| Dataset | Type | Size |
|---|---|---|
| Sri Lakshmi Packaging Industries (fictional Chennai box maker) | Synthetic Tally-style ledger: Bills, Receipts, Parties + message and reply history | 19 buyers, 65 invoices, 32 receipts |
| Demo snapshot (`data/demo_seed/`) | Built once by the real agent: 9 AI-drafted letters covering every step and edge case, plus buyers in every stage after approval | restores instantly, no AI cost |
| Official law texts | MSMED Act 2006 (Gazette copy), Income-tax Act 2025 s.37, RBI policy (4 Dec 2026, Bank Rate 6.25%), RBI circular on traders, RBI FAQ, PIB note on ODR | 25 citable chunks |
| Eval sets (labelled, synthetic) | Eligibility (60 random + 12 golden), interest (40 + 2), ladder (40), law retrieval (32 + 16 held-out), robustness (10), AI drafts (40) | 252 cases |

## 5. Prompts used during vibe coding

See `docs/PROMPTS_USED.md` (key prompts to Claude Code, in order, plus the agent's own prompts).

## 6. Iterations

See `docs/ITERATIONS.md` (18 iterations) and `docs/BUILD_JOURNAL.md` (the full story). Highlights:
- **Plan v1 → v2** after a 4-expert review: one thread per buyer, rules-bounded strategist, strategic-buyer setting, exact acceptance rules.
- **AI drafts:** silent fallbacks traced to the reasoning model running out of output tokens; fixed.
- **Interest-only buyers** got a "₹0" reminder; the ladder and critic were fixed.
- **Law retrieval 87.5% → 100%:** gate tuned on data, hybrid search, legal query rewriting; a held-out set checks for overfitting.
- **Reliability:** network timeout, rerank cache, idempotent outbox, 3× faster parallel preparation.
- **From prototype to product:** after "approve" the letter now goes somewhere (mailbox, advocate desk, ODR pack), and replies move it to the next queue. The app opens on a business mid-week, not empty.
- **Trust:** citations open the exact Gazette page, highlighted. Legal notices are signed by counsel on a review desk; signing is blocked if an edit changes the claim.
- **Design:** a senior-UX review (12 fixes), then a move from playful to professional: one icon set, colour only for meaning, consistent cards, left navigation, light/dark mode.

## 7. Evaluation results

| Check | Result |
|---|---|
| Production-readiness score (self-review agent, threshold 95) | **99.7 / 100** |
| Automated tests | **68/68** (81% coverage) |
| Click-everything check (every button on every page, then every button inside dialogs) | **59 clicked, 0 failures** |
| Eligibility & due dates (independent oracle + hand-checked) | **100%** (72/72) |
| Statutory interest (day-by-day oracle ±₹1 + hand calcs) | **100%** (42/42) |
| Escalation ladder (hand-labelled) | **100%** (40/40) |
| Law retrieval: tuned / offline / held-out | **97% / 100% / 81%** |
| Robustness | **100%** (10/10) |
| AI drafts (critic + independent judge) | **100%** (40/40); judge v1 gave 37.5% because it believed s.16 is simple interest; fixed by giving the judge the law text |
| Expert reviews | 80 findings over 4 rounds (expert personas, AI reviewers, senior UX): all triaged, 0 high/medium open |
| Total AI cost (build + all evals) | about $0.10 of the $10 course credit |

Details: `docs/EVALS.md`, `docs/SELF_REVIEW.md`, `docs/REVIEWS.md`.

## 8. Learnings

1. **Let code do maths and law, and let AI do judgement and words.** That split made the agent testable (100% on 114 eligibility/interest cases against an independent oracle) and safe.
2. **Traces beat intuition.** The first "working" run was silently using fallback templates. Only the per-step trace showed it.
3. **Bound the AI with rules.** The strategist can only choose among allowed steps, and only gentler, never harsher. A guard enforces it.
4. **Evaluate the right way.** Use an independent oracle for numbers, a different model as the judge for writing, and a held-out set for anything you tuned.
5. **Human-in-the-loop is a product feature.** "Nothing leaves without your approval" is what makes an owner trust an agent that writes to their biggest customers.
6. **Free-tier limits are real.** Rerank quotas and slow calls need caches, timeouts and fallbacks from day one.
7. **"Approve" is not the end of an agent.** Real value comes from what happens next: delivery, a professional reviewing the legal step, and closing the loop when money arrives.
8. **Proof beats claims.** Showing the exact page of the law did more for trust than any wording.
9. **How I used AI coding tools:**
   - Claude Code was my pair-programmer for planning, building, testing and reviewing.
   - I acted as the product manager: I set the problem, the legal rules and the quality bar, approved each plan, and asked for expert reviews and a self-review gate before calling anything done.
