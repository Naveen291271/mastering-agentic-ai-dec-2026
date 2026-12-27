# DuesPilot: architecture

## One picture

```mermaid
flowchart TD
    U["Owner: Streamlit web app"] -->|"Monday: prepare this week's follow-ups"| P
    subgraph core["Deterministic core: plain code, exact, tested"]
      P["Cycle planner"] --> L["Ledger loader + validation"]
      P --> R["rules.py: protected by the MSMED Act? from which date?"]
      P --> I["interest.py: s.16 compound interest, monthly rests, 3x RBI Bank Rate"]
      P --> D["ladder.py: which steps are ALLOWED for this buyer"]
    end
    P -->|"one case per buyer"| G
    subgraph agent["Case agent: LangGraph, one thread per buyer, SQLite checkpointer"]
      G["strategist: AI picks within allowed steps"] --> LL["law_lookup: RAG tool"]
      LL --> W["writer: AI drafts"]
      W --> K["critic: code checks every rupee, section, tone"]
      K -->|"fail, 1 retry"| W
      K -->|"fail twice"| T["safe template"]
      K -->|"pass"| A{{"approval: human-in-the-loop pause"}}
      T --> A
      A -->|"approve / edit"| O["outbox: route + deliver + memory"]
      A -->|"regenerate + feedback"| W
      A -->|"skip"| E(("end"))
      O --> E
    end
    O -->|"steps 1-3"| MB["Mailbox: email + PDF letter"]
    O -->|"step 4"| ADV["Advocate desk: review, sign, issue"]
    O -->|"step 5"| ODR["ODR filing pack"]
    LL --> PC[("Pinecone: official law index + reranker")]
    LL --> BM[("BM25 keyword fallback")]
    G --> OR["OpenRouter: DeepSeek v4.1 Flash, free fallbacks, cache, budget stop"]
    W --> OR
    O --> DB[("SQLite memory: buyers, invoices, messages, replies, cases, audit")]
    G -.->|"trace"| LS["LangSmith tracing"]
```

## The workflow after approval (routing between queues)

| Approved step | Goes to | Next action | Then |
|---|---|---|---|
| 1 friendly, 2 firm, 3 tax note | **Delivered** to the local mailbox (`runtime/mailbox/*.eml` with the PDF letter attached) | Wait for the buyer's reply | **Sent · awaiting reply** |
| 4 legal notice | **With advocate** queue | Advocate edits, then **Approve & send** (the DRAFT line is removed), or **Return** | Delivered → **Sent** / back to the owner |
| 5 ODR pack | **ODR · ready to file** | Owner files on odr.msme.gov.in, enters the reference | **ODR · filed** |
| Any sent message | Owner logs the reply | 💰 Paid → payments recorded on the oldest invoices first · 🗓️ Promised → hold until the date · ⚠️ Disputed → never chased | **Paid · closed** / **Promised** / **Disputed** |

`duespilot/workflow.py` owns these moves and `duespilot/delivery.py` writes the email and PDF. Swapping local delivery for SMTP or WhatsApp later is a one-function change.

## Why each part exists

| Part | What it does | Why this design |
|---|---|---|
| **Deterministic core** (`rules.py`, `interest.py`, `ladder.py`) | Eligibility, due dates, statutory interest, allowed steps | Money and law must be exact and explainable. Plain code is tested against an *independently written* oracle (100% match on 114 cases) |
| **Cycle planner** (`agent/planner.py`) | Turns the ledger into one case per buyer with complete facts | The owner's mental model is "this week's follow-ups". Facts are computed once and shared by every step |
| **Case agent** (`agent/graph.py`, LangGraph) | Strategist → law lookup → writer → critic → approval → outbox | A graph gives explicit control flow, retries, a human pause (`interrupt`) and saved state (checkpointer). One **thread per buyer** keeps pauses independent and restart-safe |
| **Strategist** (AI) | Picks the step *within* the allowed set; tone; interest-waiver offer; a 2-sentence reason | Judgement (reading replies, relationship) is where AI adds value. A **guard** rejects any step outside the rules |
| **Law lookup** (RAG tool) | Exact sections the step needs + semantic search for support | Every legal sentence must be grounded in the official text (Gazette copy of the MSMED Act, incometaxindia.gov.in, RBI, PIB) |
| **Writer** (AI) | Drafts the message from facts + allowed citations | Good writing in Indian business English, with an exact facts block so it never computes numbers |
| **Critic** (code) | Every ₹ must equal a calculator value; only allowed sections; invoices in this case; required content; no threats; length | Cheap, deterministic, explainable. Catches AI slips before the owner sees them |
| **Safe templates** | Pre-written, critic-passing messages per step | The product still works if the AI is down, over budget or wrong twice |
| **Approval (HITL)** | Approve / edit / redraft with feedback / skip | Handout rule: write actions need a human. Nothing leaves without approval |
| **Outbox** | Records the approved message (simulated), next follow-up date, ODR pack for step 5 | Safe demo; the audit trail shows who approved what and when |
| **Memory** (SQLite) | Messages, replies, promises, cases, audit | Week-to-week behaviour: broken promises escalate, recent contact holds, strategic buyers stay gentle |
| **LLM client** (`llm.py`) | JSON output + one repair, retries, fallback chain, cache, budget stop, cost log | Reliability and cost control on course credits |

## The escalation ladder

| Step | Message | Earliest (days overdue) | Extra conditions |
|---|---|---|---|
| 1 | Friendly reminder | 1 | First contact is always friendly. No law, no interest |
| 2 | Firm reminder | 16 | States statutory interest (s.15, s.16). Optional waiver offer |
| 3 | Tax-deduction note to the finance team | 46 | Income-tax Act 2025 s.37(2)(g) + s.23. Skipped when only interest is due |
| 4 | Legal notice **draft** (for the advocate/CA) | 76 | s.15–18, 15 days to pay. Saved, not sent |
| 5 | ODR reference pack | 121 | Only after a legal notice whose 15 days have passed |

Rules on top of this:
- never skip a step;
- wait 7 days between contacts;
- a future promise holds the buyer, and a broken promise moves them up one step;
- strategic buyers are capped at step 2 unless the owner overrides;
- invoices not covered by the Act get steps 1–2 only;
- disputed invoices are never chased.

## Documented legal assumptions (change in one place)

1. **Acceptance.** It is the delivery date unless the buyer objected in writing within 15 days. If the objection was later resolved, acceptance is the resolution date. An open objection means the invoice is disputed (MSMED Act s.2(b)).
2. **Due date.** The agreed days, capped at 45. With no written agreement, 15 days. Interest runs from the day after (s.15, s.16).
3. **Who is covered.** Only micro and small suppliers, not traders, and only for supplies after Udyam registration (s.2(n); OM 2 Jul 2021; Supreme Court, *Silpi Industries* 2021).
4. **Interest.** Monthly rests from the start date. The Bank Rate in force on the first day of each rest applies (`config/bank_rate.yaml`, from RBI policy statements; currently 6.25% from 4 Dec 2026). Payments go to principal first, and interest stops once the principal is paid.
5. **Old dues.** Over 3 years past due is flagged as possibly time-barred.

## Data flow, in one example

> **Kaveri Fresh Foods**: 4 overdue invoices, ₹13,08,620 outstanding. The calculator computes **₹60,337** of interest. Kaveri already got steps 1–3, the last on 7 Dec. The ladder allows step 4 (or the gentler step 3).
> **Strategist:** "Step 3 on 7 Dec got no reply, and Ramesh's 12 Nov 'MD approval pending' has no date → legal notice draft." **Law lookup** attaches s.15, s.16, s.17 and s.18. The **writer** drafts, and the **critic** confirms every ₹ figure and section.
> ⏸ **Lakshmi** reviews and approves. The outbox saves it as a **draft for her advocate**, and the next follow-up is set to 12 Jan.

## Tech

Python 3.12 · LangGraph 1.3 (StateGraph, `interrupt`, `SqliteSaver`) · LangChain-OpenAI → OpenRouter (`deepseek/deepseek-v4.1-flash`; free fallbacks `z-ai/glm-5.3:free`, `nvidia/nemotron-3.5-super-vl:free`; judge `openai/gpt-5-nano`) · Pinecone (integrated `llama-text-embed-v2`, `bge-reranker-v2-m3`) + `rank-bm25` · SQLite · Streamlit 1.68 + Plotly · fpdf2 · LangSmith tracing · pytest + Streamlit AppTest · ruff.
