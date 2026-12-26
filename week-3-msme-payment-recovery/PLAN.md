# DuesPilot: plan (v2, after expert review; see section 14)

*Get small businesses paid on time. Polite first, firm when needed, and always within the law.*

Week 3 project: "Build your AI agent", code track (LangChain + LangGraph).
Quality bar: production grade, as if submitting on 30 Jan 2027. Aim: Builder of the Week.

---

## 1. The one-liner (handout format)

> DuesPilot helps **the owner of a small Indian manufacturing or services business (Udyam-registered micro/small enterprise)** **recover overdue invoices from buyers** in **a web app**. It replaces the **weekly ritual of scanning the Tally ledger, phoning buyers and typing reminder messages**, which takes **4 to 6 hours a week and still leaves lakhs stuck for 100+ days**.
> On its own, using **8 tools**, it checks which invoices the law protects, calculates the statutory interest, chooses the next step for each buyer, and drafts the message with the exact legal citation.
> It **hands off to the owner before anything is sent**, and also when the facts are unclear (disputed delivery, missing acceptance date).
> **It works when an owner can review and approve a full week of follow-ups for 40 invoices in under 10 minutes, with ≥95% of eligibility and interest decisions correct.**

## 2. The problem

- About ₹8.1 lakh crore owed to MSMEs is stuck in delayed payments (Economic Survey 2025-26). The average wait is 73 days (Recordent 2026).
- The law already protects micro and small suppliers:
  - **MSMED Act 2006**:
    - s.15: pay within the agreed period, capped at 45 days. With no written agreement, 15 days.
    - s.2(b): appointed day.
    - s.16: compound interest with monthly rests at 3× the RBI Bank Rate, even if the contract says otherwise.
    - s.17: recovery.
    - s.18: reference to the Facilitation Council (now via the MSME ODR portal).
    - s.23: the buyer cannot deduct this interest for tax.
  - **Income-tax Act 2025, s.37(2)(g)** (was s.43B(h) of the 1961 Act): a buyer that pays a micro or small supplier late cannot deduct that expense until it is actually paid.
- Owners don't use the law, for four reasons:
  - fear of losing the customer;
  - they don't know the interest amount or the right wording;
  - no time to chase dozens of invoices;
  - the ODR complaint feels like legal paperwork.

## 3. What DuesPilot does differently (vs Recordent, AI Accountant, Swipe, Tally/Zoho reminders)

1. **Eligibility engine.** It first decides whether the law even applies to each invoice: micro or small (not medium), Udyam registration before the supply, not a trader, acceptance or deemed acceptance. It explains why in plain words.
2. **Exact statutory interest.** Monthly compounding at 3× the Bank Rate, using the rate history. The number is calculated in code and never by the AI.
3. **Per-buyer strategy.** The ladder is: friendly reminder → firm reminder → a note to the buyer's finance team about the tax deduction → legal notice → ODR pack. The agent picks the rung from buyer history, amount, days overdue and relationship value. Code guards stop it from skipping rungs.
4. **Grounded messages.** Every legal claim cites the actual section, retrieved by RAG from official texts. A critic checks every ₹ figure against the calculator.
5. **ODR filing pack.** It generates the case summary, invoice schedule, interest sheet and draft statement of claim. The owner files it.
6. **Memory.** It remembers promises to pay ("will pay on 10th"), past replies and outcomes, and follows up automatically.

## 4. Users

| Persona | Need |
|---|---|
| **Owner** (primary). *Lakshmi, 44, runs Sri Lakshmi Packaging Industries (fictional), Ambattur, Chennai, 28 staff, Udyam: Small* | "Get my money without spoiling relationships, in 10 minutes a week" |
| **Accounts executive** | Upload the ledger, prepare drafts for the owner |
| **CA / advisor** (channel) | Run it for many clients and check the legal notices |

## 5. Agent framework (handout Part 2)

| Field | Answer |
|---|---|
| Agent goal | Turn an overdue ledger into approved, legally grounded follow-ups and track them until paid |
| Where it's used | Web app (Streamlit). Later: WhatsApp and email |
| Steps, in order | 1. Load and validate the ledger 2. Check eligibility 3. Calculate interest 4. Load buyer memory 5. Pick the ladder step 6. Retrieve the law 7. Draft the message 8. Critic review (+1 rewrite) 9. **Human approval** 10. Outbox + memory update 11. Schedule the follow-up / ODR pack |
| Tools (read) | `load_ledger`, `check_eligibility`, `calculate_interest`, `get_buyer_history`, `search_law` (RAG) |
| Tools (write, need approval) | `queue_message` (outbox), `record_promise`, `generate_odr_pack` |
| Memory | Per run: LangGraph state + SQLite checkpointer (pause and resume at approval). Long-term: SQLite store with buyers, messages, promises, outcomes, escalation level |
| Never does | Send anything without approval. Threaten beyond what the law allows. Contact anyone not in the buyer's contact list. Give legal advice (adds a disclaimer). Invent numbers (all ₹ come from the calculator). Escalate a disputed invoice |
| Human-in-the-loop | (a) Before every outgoing message: approve, edit, skip or regenerate. (b) When facts are unclear: confirm the acceptance date or dispute status. (c) Before a legal notice or ODR pack: an extra confirmation |
| When something breaks | Bad rows → quarantined with the reason, shown to the user. LLM error → retry with backoff → fallback model → safe template. RAG "not found" → no citation, flagged. Pinecone down → local keyword search over the same law text |
| How we know it worked | Eligibility and interest accuracy ≥95% (target 100%) on a labelled synthetic set. Ladder choice ≥90%. Grounding ≥95%. 40 invoices reviewed in under 10 minutes |

## 6. Architecture

```
Streamlit UI (multi-page)
  Dashboard · Invoices · Action Queue (HITL) · Buyers · Ask the Law · ODR Pack · Outbox & Audit
        │
        ▼
LangGraph orchestrator (StateGraph, SQLite checkpointer)
  load_ledger ─► validate ─► eligibility ─► interest ─► plan_buyers
                                                       │ (fan-out per buyer: Send API)
                                                       ▼
                         buyer subgraph: memory ─► strategist(LLM, guarded) ─► law_lookup(RAG)
                                         ─► writer(LLM) ─► critic(code + LLM) ─┬─► rewrite (max 1)
                                                                               ▼
                                                           interrupt() ◄── owner approves/edits/skips
                                                                               ▼
                                                   outbox (write) + memory update + follow-up date
        │
        ├── Deterministic core: rules.py (eligibility), interest.py (s.16 maths), ladder.py (allowed moves)
        ├── RAG tool: official law corpus → chunks → Pinecone (namespace msme_law) → rerank → gate
        │      (reuses the Week 2 Fine Print Decoder pipeline ideas; local BM25 fallback)
        ├── LLM client: OpenRouter (primary deepseek-v4.1-flash, fallback free model), cache, budget guard
        ├── Store: SQLite (buyers, invoices, messages, promises, audit log)
        └── Tracing: LangSmith (project "duespilot")
```

**Model choice:** `deepseek/deepseek-v4.1-flash` ($0.05/M in, $0.24/M out, tools + structured output). Fallback: a free model. The eval judge uses a *different* model family. Expected total spend for build, evals and demo is about $1–3 of the $10 course credit.

## 7. Data (all synthetic, realistic, clearly fictional)

- **Supplier:** Sri Lakshmi Packaging Industries (fictional), Udyam "UDYAM-TN-02-0041873" (fictional format), Small enterprise, registered 14-Mar-2023. Products: corrugated boxes, printed cartons.
- **12 fictional buyers:** FMCG, pharma distributor, electronics assembler, agro exporter, and others. Contacts on `example.in` addresses. Different payment behaviour: good payer, chronic late payer, disputer, "promised but didn't pay".
- **About 48 invoices** in a Tally-style export with these edge cases:
  - no written agreement (15-day rule);
  - agreed 60 days (capped to 45);
  - objection raised and resolved (acceptance date shifts);
  - partial payments, credit notes, GST-inclusive totals;
  - an invoice dated before Udyam registration (not covered);
  - a medium-enterprise sister unit's invoice (not covered);
  - a disputed invoice (no escalation);
  - already paid late (interest-only claim);
  - Bank Rate changes during the period.
- **Payment and reply history** for memory.

## 8. Law corpus for RAG (official, public sources only)

| Document | Source |
|---|---|
| MSMED Act 2006 (full text) | indiacode.nic.in / dcmsme.gov.in |
| Income-tax Act 2025, s.37(2)(g) + s.43B(h) of the 1961 Act | incometaxindia.gov.in |
| RBI press releases on the Bank Rate (2025–26) | rbi.org.in |
| MSME notification on retail and wholesale traders (2 Jul 2021) | msme.gov.in |
| MSME ODR portal guidelines / FAQ | odr.msme.gov.in |
| MCA Form MSME-1 (half-yearly return of dues to MSEs) | mca.gov.in |

If a page can't be fetched cleanly, we use the official PDF. No unofficial or paywalled sources.

## 9. UI (product quality)

- Clean, modern Streamlit theme with a custom CSS layer, Indian ₹ formatting (₹4,80,000) and Indian dates.
- **Dashboard:** total overdue, statutory interest accrued, recovered this month, ageing chart, "needs your approval" count.
- **Action Queue (the core screen):** one card per buyer: amount, days overdue, ladder step with reason, draft message (editable), cited law (expandable), Approve / Edit / Skip / Regenerate.
- **Invoices:** filterable table with eligibility badges and plain-language reasons.
- **Buyer timeline:** messages, replies, promises, outcomes.
- **Ask the Law:** RAG Q&A with citations and a "not legal advice" banner.
- **ODR Pack:** generate and download.
- **Outbox & Audit log:** every action, who approved it, when.
- Disclaimer banner: "Demo with fictional data · not legal advice".

## 10. Evaluation (synthetic, labelled)

| Suite | What | Cases | Target |
|---|---|---|---|
| Rules | Eligibility decisions + reason codes | 50 | 100% |
| Interest | s.16 maths vs hand-computed values | 30 | 100% (±₹1) |
| Ladder | Next step chosen (strategist + guard) | 40 | ≥90% |
| Drafts | Amounts exact, correct citation, right tone, no forbidden claims (code checks + LLM judge) | 40 | ≥95% |
| RAG | Law Q&A: recall@5, faithful, refuses unanswerable | 30 | ≥95% / refuse ≥90% |
| Robustness | Malformed CSV, missing columns, LLM down, Pinecone down | 15 | 100% handled |
| HITL | Nothing reaches the outbox without approval; resume after restart | 10 | 100% |

## 11. Self-review agent (production-readiness gate)

`selfreview/` runs everything and outputs a **Production Readiness Score (0–100)**:
- tests and evals (weighted by suite);
- lint, type checks and secret scan;
- UI smoke tests (Streamlit AppTest);
- docs completeness;
- persona review checklists.

Then: fix, re-run, repeat until **≥95**. Reviews are recorded in `docs/REVIEWS.md` from four expert personas:
1. AI engineer (code and architecture);
2. product manager (workflows and value);
3. CA / MSME-law specialist (legal correctness);
4. UX designer (UI).

## 12. Deliverables

- Code: `week-3-msme-payment-recovery/` (not pushed until you approve).
- Docs:
  - `README.md`;
  - `docs/ARCHITECTURE.md` (diagram);
  - `docs/EVALS.md`;
  - `docs/REVIEWS.md`;
  - `docs/PROMPTS_USED.md` (vibe-coding prompts, which the handout requires);
  - `docs/ITERATIONS.md`;
  - `docs/SUBMISSION.md` (source for the Google Doc).
- Study material in `my-work/study-artifacts/week-3/`:
  - project-guide artifact;
  - 5-minute and 45-minute demo scripts.
- Not done by me: demo video, git push.

## 13. Build order

1. Deterministic core (rules, interest, ladder) + unit tests.
2. Synthetic data generator + labelled eval sets.
3. Law corpus ingest + RAG tool (+ fallback) + RAG eval.
4. LLM client (cache, fallback, budget) + LangGraph agent + HITL + memory.
5. Streamlit UI.
6. Eval runner + self-review agent → iterate to ≥95.
7. Expert reviews → fixes.
8. Docs, artifact, demo scripts.

---

## 14. Expert review of the plan (v1 → v2): what changed and why

### 🛠️ AI engineer
| Issue in v1 | Change in v2 |
|---|---|
| Fan-out (Send) with `interrupt()` inside parallel branches is fragile and hard to show in a UI | **One LangGraph thread per buyer case** (`thread_id = case id`). A cycle planner creates the cases, and each case graph runs until `interrupt()` before the outbox. The UI lists pending cases and resumes each one with `Command(resume=decision)`. Survives a restart (SQLite checkpointer) and makes each audit trail clean |
| An LLM-only strategist would be hard to evaluate and explain | **A hybrid policy.** `ladder.py` computes the *allowed* steps and a recommended step from rules. The LLM picks within the allowed set, adjusts tone and writes the reason. The guard rejects anything outside the set |
| An LLM critic on every draft costs money and adds noise | The **code critic is mandatory**: every ₹ figure and date must match the calculator, cited sections must come from the retrieved set, and no forbidden phrases. The LLM critic is used only in evals |
| The tests would need the API | **A fake LLM** (deterministic stub) so the full test suite runs offline and costs nothing |
| Mixing the law corpus into the Week 2 index is messy | A separate Pinecone index, `duespilot-law` (integrated embeddings, free tier), plus a local BM25 fallback |
| Cost control | SQLite response cache (prompt + model hash), a budget guard that stops paid calls at $6, a per-call cost log |

### 📦 Product manager
| Issue | Change |
|---|---|
| No clear weekly habit | The main flow is a **Weekly cycle**: Monday → upload the ledger (or keep last week's) → "Prepare this week's follow-ups" → approve the queue in about 10 minutes |
| Owners fear harming key customers | A **relationship setting per buyer** ("Strategic: keep gentle" caps the ladder at a firm reminder unless the owner overrides) |
| Memory needs real inputs | **Log a reply** button: promised a date / disputed / paid / no reply. It feeds memory and next week's step |
| Interest is better as leverage than as a demand | A **"waive interest if paid by date X" offer**, a negotiation lever owners actually use |
| Setup | A **business profile** first-run screen (Udyam number, category, registration date). Eligibility depends on it |
| Value proof | Dashboard KPIs: overdue, interest accrued, **recovered this month**, average days to pay (DSO) |

### ⚖️ CA / MSME-law specialist
| Issue | Change |
|---|---|
| Acceptance rules must be exact | **Deemed acceptance**: no written objection within 15 days of delivery → the *delivery date* is the acceptance date. If an objection is later resolved → the acceptance date is the resolution date. **Due date**: the agreed date, capped at acceptance + 45 days. With no agreement, acceptance + 15 days (the appointed day). Interest runs from the day after the due date |
| Registration timing | Covered only if **Udyam registration predates the supply/contract** (Supreme Court: *Silpi Industries* 2021, *Mahakali Foods* 2022 line). A later registration doesn't cover earlier invoices |
| Who is excluded | **Medium enterprises** (not a "supplier" under s.2(n)). **Retail and wholesale traders** (Udyam only for priority-sector lending, OM 2-Jul-2021). Shown with a plain-language reason |
| Bank Rate changes | Apply the Bank Rate in force at each monthly rest (a documented assumption, configurable). Rates from RBI press releases, kept in `config/bank_rate.yaml` with sources |
| Old dues | Flag invoices over ~3 years overdue as **possibly time-barred (Limitation Act)**: "consult your advocate" |
| Tax lever wording | State facts only: "under s.37(2)(g) of the Income-tax Act 2025, the deduction for this purchase is allowed only on actual payment". No threats. Also mention the **MSME-1 half-yearly disclosure** for companies |
| Disputed invoices | Never escalate. Suggest resolving and logging the outcome |
| Legal notice and ODR pack | Marked **"Draft: review with your advocate/CA before sending"**. ODR = reference under s.18 |

### 🎨 UX designer
| Issue | Change |
|---|---|
| Agents feel like black boxes | A **live "agent steps" panel** while preparing the queue (Checked eligibility → Calculated interest → Chose step → Retrieved law → Drafted → Checked). Great for the demo too |
| Too much on one screen | Action Queue cards with **progressive disclosure**: amount, step and reason up front; draft, law and maths behind expanders |
| Trust | Every ₹ figure has a "show calculation" popover (monthly rests table) |
| Polish | Consistent colour meaning (green paid · amber due soon · red overdue · grey not covered), Indian number format, toasts, empty states, a **"Reset demo"** button |

### 🔐 Security and privacy (cross-check)
- Secrets only in `.env` (gitignored). A secret scan runs in the self-review.
- Buyer data stays in local SQLite. LangSmith tracing can be turned off (`LANGSMITH_TRACING=false`). Demo data is fictional.
- The outbox is simulated. **No real email or WhatsApp is ever sent.**

### Final architecture (v2)
```
UI (Streamlit) ── Weekly cycle ──► Cycle planner: load+validate ledger → eligibility → interest → create cases
                                         │  (one case per buyer with eligible overdue dues)
                                         ▼
          Case graph (thread per case, SQLite checkpointer)
          memory → policy(rules) → strategist(LLM within allowed steps) → law_lookup(RAG tool)
          → writer(LLM) → code critic ─fail→ rewrite(1) ─fail→ safe template
          → interrupt(): owner Approve / Edit / Skip / Regenerate
          → outbox (simulated send) + memory + next follow-up date
Side tools: Ask the Law (RAG Q&A) · ODR pack generator · Log reply · Reset demo
```
