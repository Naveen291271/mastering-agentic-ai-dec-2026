# 🧾 DuesPilot

**Get paid on time. Polite first, firm when needed, and always within the law.**

DuesPilot is an AI agent for **Indian micro and small businesses** whose buyers pay late. Every week it:
1. checks every invoice against the **MSMED Act 2006**;
2. calculates the **statutory interest** (compound, monthly rests, 3× the RBI Bank Rate);
3. picks the right next step for each buyer;
4. drafts the message with the exact legal citation;
5. **waits for the owner's approval** before anything goes out.

When a buyer ignores a legal notice, it prepares the **MSME ODR complaint pack**.

> Week 3 project, *Mastering Agentic AI* (Maven · The Gen Academy, Dec 2026 cohort). Code track: LangChain + LangGraph.
> **Demo with fictional data. Not legal advice. Messages are simulated; nothing is really sent.**

## The problem

- About **₹8.1 lakh crore** owed to MSMEs is stuck in delayed payments (Economic Survey 2025-26), and the average wait is 73 days.
- The law already protects micro and small suppliers:
  - pay within 45 days (MSMED Act s.15);
  - otherwise compound interest at 3× the Bank Rate (s.16);
  - and the buyer loses its tax deduction until it pays (Income-tax Act 2025 s.37(2)(g)).
- Owners rarely use any of this. They fear upsetting customers, don't know the numbers, and have no time.

## What DuesPilot does differently

Reminder tools (Tally, Zoho, Swipe, Recordent) send templates. DuesPilot adds:
1. **An eligibility engine.** Is this invoice protected? It checks micro/small, not a trader, registered before the supply, and the acceptance rules, with the reason in plain words.
2. **Exact statutory interest**, with a month-by-month "show calculation".
3. **A per-buyer strategy** on a 5-step ladder: friendly → firm → tax-deduction note → legal notice draft → ODR pack. Rules decide the allowed steps, and the AI chooses within them.
4. **Grounded messages.** Every legal claim cites the official text, and a code critic checks every ₹ figure.
5. **Memory.** Promises, replies and history change next week's step.

## Quick start

```bash
cd week-3-msme-payment-recovery
uv sync
cp .env.example .env            # add OPENROUTER_API_KEY, PINECONE_API_KEY (LangSmith optional)
uv run python -m duespilot.law.search      # one-time: build the law index (official texts already in data/law)
uv run streamlit run app/app.py            # open http://localhost:8501
```
No keys? Set `DUESPILOT_OFFLINE=1`. The app still works with safe templates and local law search.

## The workflow (what you click)

The app opens on a business **mid-week**: 9 AI-drafted letters are waiting for approval and buyers sit in every pipeline stage
(restored from `data/demo_seed/`, built once by the real agent with `uv run python -m data.build_demo_seed`).

```
 ⬆️ Upload ledger ─► ✨ AI drafts letters ─► 📥 APPROVALS ─┬─ reminder / tax note ─► 📬 emailed (.eml + PDF) ─► Awaiting reply
   (Tally .xlsx)      (1 click, ~1 min)     read · edit ·  ├─ legal notice ─► ⚖️ With advocate ─► approve & send ─► Awaiting reply
                                            rewrite · ✅   └─ ODR pack ─► 📁 ODR to file ─► enter reference ─► 🏛️ Filed
 FOLLOW-UPS: Awaiting reply ─► 💰 Paid (dashboard updates) · 🗓️ Promised (held till date) · 🧾 Part paid · ⚠️ Disputed (never chased)
```

| Page | What you see | What you do |
|---|---|---|
| **Home** | What needs you today, overdue money, interest you can claim, recent activity | **⬆️ Upload ledger** or **✨ Run AI follow-ups** |
| **Approvals (9)** | Inbox: letter list on the left; the AI letter on letterhead, *✨ AI-drafted* badge, 4 safety checks, *why this step*, where it will go | **✅ Approve** (moves to the next letter), **✏️ Edit**, **✨ Rewrite with AI** (Shorter / Warmer / Firmer…), **Skip** |
| **Follow-ups** | Board: With advocate · Awaiting reply · Promised · Disputed · ODR to file · ODR filed · Paid | Click a card: **Review notice**, **Log reply** (Paid / Promised / Part paid / Disputes), **File ODR case** |
| **Buyers** | Every buyer's dues, stage and full timeline | Log a call, strategic-buyer override |
| **Invoices** | Every bill checked against the law, with month-by-month interest | Upload this week's ledger |
| **Ask the law** | Plain-English answers with the exact section | Ask a question |
| **Activity** | Delivered letters (PDF/.eml), ODR packs, audit trail | Download |
| **Settings** | Profile, AI status, demo reset (*work in progress* or *fresh start*) | Reset |

## Architecture

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). In short: deterministic core (rules, interest, ladder) → LangGraph case agent (strategist → law lookup (RAG) → writer → critic → ⏸ owner approval → outbox) → SQLite memory, with OpenRouter (DeepSeek v4.1 Flash + free fallbacks), Pinecone + BM25 and LangSmith tracing.

## Quality

| Check | Result |
|---|---|
| **Production-readiness score** (self-review agent, threshold 95) | **99.7 / 100** · [`docs/SELF_REVIEW.md`](docs/SELF_REVIEW.md) |
| Automated tests (rules, agent, human-approval gate, restart, UI click-through, regressions) | **54/54 pass** |
| Eligibility & due dates vs an independent oracle + hand-checked cases | **72/72 (100%)** |
| Statutory interest vs a day-by-day oracle (±₹1) + hand calculations | **42/42 (100%)** |
| Escalation ladder (hand-labelled) | **40/40 (100%)** |
| Law retrieval: tuned set / offline fallback / **held-out (never tuned)** | **97% / 100% / 81%** |
| Robustness (bad files, AI down, Pinecone down, budget) | **10/10** |
| AI drafts: code critic + independent judge (Claude Haiku judging DeepSeek) | **40/40 (100%)** |
| Expert reviews: 5 personas + 4 AI reviewer personas | 55 findings: 47 fixed, 10 accepted · [`docs/REVIEWS.md`](docs/REVIEWS.md) |

Run them yourself: `uv run pytest` · `uv run python -m evals.run_evals` · `uv run python -m selfreview.run`

## Project layout

```
duespilot/          rules.py · interest.py · ladder.py · ledger.py · store.py · llm.py · odr.py
  agent/            planner.py · graph.py (LangGraph) · prompts.py · critic.py · templates.py
  law/              corpus.py · search.py (Pinecone + BM25) · qa.py (Ask the law)
app/                app.py (top navigation) + ui.py (design system) + components.py (dialogs, AI run) + views/ (home, approvals, pipeline, buyers, invoices, law, activity, settings)
data/               generate_synthetic.py · synthetic/ (fictional company) · law/ (official texts + chunks)
evals/              datasets/ · oracle.py (independent implementation) · run_evals.py
selfreview/         run.py (production-readiness gate)
docs/               ARCHITECTURE · EVALS · REVIEWS · SELF_REVIEW · ITERATIONS · PROMPTS_USED · BUILD_JOURNAL · SUBMISSION
```

## Cost

Built and evaluated on the **$10 OpenRouter course credit** (total spent: about $0.10) with a hard budget stop at $6. One agent run costs well under ₹1.
