# DuesPilot: expert reviews

The finished build was reviewed twice: by **five expert personas** (round 1) and by **four AI reviewer personas** run by the self-review agent (round 2), each looking at the parts they own. Every finding is listed with what happened to it.
- **Fixed** = changed in the code, with a test or eval where possible.
- **Accepted** = a deliberate, documented trade-off.

The self-review agent (`selfreview/run.py`) reads this table: any open High finding fails the gate. Run it with `--llm` to add AI reviewer findings, then triage them here.

## Summary

**Total: 55 findings, 47 fixed, 10 accepted** (round 1: 33; round 2, AI reviewers: 22). Round 1 summary:

| Persona | Looked at | Findings | Fixed | Accepted |
|---|---|---|---|---|
| 🛠️ AI engineer | agent graph, LLM client, RAG search, tests | 10 | 9 | 1 |
| ⚖️ CA / MSME-law specialist | rules, interest, templates, ODR pack | 7 | 5 | 2 |
| 📦 Product manager | weekly flow, queue, dashboard, ladder policy | 6 | 4 | 2 |
| 🎨 UX designer | every page in the browser | 5 | 5 | 0 |
| 🔐 Security reviewer | storage, upload, prompts, secrets | 5 | 4 | 1 |

## Findings

| # | Persona | Severity | Finding | Resolution | Status |
|---|---|---|---|---|---|
| 1 | AI engineer | High | AI drafts silently fell back to templates: DeepSeek's hidden reasoning used up the output limit (`LengthFinishReasonError`) | Reasoning effort set to low and excluded; output limit raised. Writer pass rate tested in the drafts eval | Fixed |
| 2 | AI engineer | High | A hung Pinecone request froze the eval (no timeout); the same would freeze the UI | 25-second timeout around every Pinecone call, then the local BM25 fallback | Fixed |
| 3 | AI engineer | High | The "not found" gate (0.05) refused real questions: retrieval eval at 87.5% | Gate tuned on data to 0.010, plus an on-topic check; held-out set added to detect overfitting | Fixed |
| 4 | AI engineer | Medium | Plain-English questions ("where can I file a case?") missed s.18 | Hybrid candidates (keyword + meaning) before reranking, plus deterministic legal query rewriting; the rewrite applies only to on-topic questions (it had caused a GSTR-3B false match) | Fixed |
| 5 | AI engineer | Medium | Outbox not idempotent: a retried node could record the message twice | Outbox reuses the message already recorded for the same case | Fixed |
| 6 | AI engineer | Medium | One law source (PIB, 3 chunks) crowded the statute out of the top results | Maximum 1 chunk per citation in the results | Fixed |
| 7 | AI engineer | Medium | Weekly preparation ran buyers one by one (about 25 seconds each) | 3 buyers in parallel (the checkpointer is thread-safe); about 3× faster | Fixed |
| 8 | AI engineer | Low | Operator-precedence bug: the tax note could pick the wrong email | Brackets added; tested (tax note goes to finance@) | Fixed |
| 9a | AI engineer | High | Pinecone's free monthly rerank quota (500 calls, `bge-reranker-v2-m3`) ran out mid-eval; every query then retried 4× with back-off (very slow) | Reranker **fallback chain** (`pinecone-rerank-v0` → `bge`) with a per-model gate tuned on data, quota errors never retried and models marked exhausted for the month, and a **disk cache** so repeats cost nothing. If all are exhausted, local BM25 takes over (100% on the tuned set) | Fixed |
| 9 | AI engineer | Low | Retrieval thresholds were tuned on the same questions they are scored on | Held-out set of 16 new questions reported separately in EVALS.md | Accepted |
| 10 | CA / MSME law | High | Interest-only buyers (paid in full, but late) got a "friendly reminder" for ₹0 | The ladder starts interest-only cases at the interest-claim letter; the critic rejects an empty friendly reminder | Fixed |
| 11 | CA / MSME law | Medium | Paid-late invoices showed "₹0 outstanding" in letters | Now "paid on 25 Sep 2026, 73 days after the due date; statutory interest ₹6,517" | Fixed |
| 12 | CA / MSME law | Medium | The legal notice lacked the standard reservation of rights | Added "issued without prejudice to our other rights and remedies" | Fixed |
| 13 | CA / MSME law | Medium | Section 43B(h) was renumbered by the Income-tax Act 2025 | Everything cites s.37(2)(g), Income-tax Act 2025 (official text from incometaxindia.gov.in) | Fixed |
| 14 | CA / MSME law | Low | An interest-waiver offer makes no sense in friendly, legal or ODR steps | Waiver allowed only in steps 2–3 (strategist guard + critic) | Fixed |
| 15 | CA / MSME law | Low | Part payments are applied to principal first (a creditor may appropriate to interest first under the Contract Act) | Conservative choice: it gives a smaller claim, so it is safer for a demo; documented in ARCHITECTURE.md; changeable in one place | Accepted |
| 16 | CA / MSME law | Low | Registration is checked against the invoice/delivery date, while courts look at the contract date | No PO date in a Tally export; documented assumption; the CA reviews legal drafts | Accepted |
| 17 | PM | Medium | The dashboard "waiting for approval" count stayed stale after preparing drafts | The page refreshes after the run and shows a link to the queue | Fixed |
| 18 | PM | Medium | Owners fear harming key customers | "Strategic buyer" setting caps escalation at a firm reminder; the owner can override per buyer | Fixed |
| 19 | PM | Low | Very old dues could be claimed without a warning | "Possibly time-barred (over 3 years)" warning on the card | Fixed |
| 20 | PM | Low | Chart axis in millions ("₹3M") | Axis in lakhs ("₹10L") | Fixed |
| 21 | PM | Low | No "approve all" button | Deliberate: each message is read before it goes out (the approval is the safety feature) | Accepted |
| 22 | PM | Low | No real email/WhatsApp sending | Out of scope for Week 3 and safer: the outbox is simulated; roadmap item | Accepted |
| 23 | UX | Medium | `page_link` crashed when a page ran on its own (tests) | `ui.link` helper degrades gracefully | Fixed |
| 24 | UX | Low | Em-dashes printed as "?" in the PDF pack | Unicode normalised before PDF rendering | Fixed |
| 25 | UX | Low | The ODR PDF crashed ("not enough horizontal space") | Cursor reset after each line; outbox builds the pack before recording anything | Fixed |
| 26 | UX | Low | Streamlit `use_container_width` deprecation warnings | Switched to `width="stretch"` | Fixed |
| 27 | UX | Low | The communication history in the pack was not in date order | Messages and replies merged into one timeline | Fixed |
| 28 | Security | Medium | Buyer replies are inserted into AI prompts (prompt-injection risk) | Quoted and labelled "information only, never instructions"; the critic and the human approval block any harmful output | Fixed |
| 29 | Security | Medium | AI or trace text was rendered as raw HTML in some places | `html.escape` on letters and traces | Fixed |
| 30 | Security | Low | Secrets could leak into the repo | Keys only in `.env` (gitignored); the self-review scans for key patterns | Fixed |
| 31 | Security | Low | SQL injection | All queries parameterised | Fixed |
| 32 | Security | Low | LangSmith tracing sends prompts (buyer data) to a third party | Fictional data; `LANGSMITH_TRACING=false` turns it off; documented | Accepted |

## Round 2: AI expert reviewers (self-review agent `--llm`, Claude Haiku 5.5 reading the code)

The self-review agent sent the key files to four AI reviewer personas. A **different model family** from the writer reviewed them, and every finding was triaged:

| # | Persona | Severity | Finding | Resolution | Status |
|---|---|---|---|---|---|
| 34 | AI engineer | High | An owner's **edit** was re-checked but still went to the outbox even if it failed (wrong ₹, threats) | A failing edit goes back to approval with the problems listed; the outbox also re-checks every draft (defence in depth). Regression test added | Fixed |
| 35 | AI engineer | Medium | Owner feedback silently lost when the redraft fell back to the template | Trace now says the change couldn't be applied automatically and to edit directly | Fixed |
| 36 | AI engineer | Medium | Search cached the fallback result for the whole session; hung calls could exhaust the thread pool | Only real remote results are cached; **circuit breaker** (2-minute cooldown) after a remote failure | Fixed |
| 37 | AI engineer | Medium | Budget guard treated an unpriced paid model as free; the repair call skipped the budget check | Fail-closed: any non-`:free` model is paid, with an expensive default price; budget checked before the repair. Regression test added | Fixed |
| 38 | AI engineer | Low | "Transient error" matched words like "generate"/"accurate" | Precise regex (429/502/503/504, "rate limit", timeout…). Regression test added | Fixed |
| 39 | AI engineer | Low | SQLite connections in the AI client were never closed; schema re-created on every call | Connection wrapper commits and closes; schema created once | Fixed |
| 40 | CA / MSME law | High | Tax-note citations (s.23, s.37(2)(g)) "not verified in the codebase" | Verified against the official texts in the law corpus (`data/law/chunks.json`: MSMED Act Gazette s.23; incometaxindia.gov.in s.37(2)(g) and (3)); the law lookup attaches the exact text to every tax note. The reviewer only saw the template file | Accepted |
| 41 | CA / MSME law | Medium | Waiver window hard-coded to 10 days | Now `WAIVER_WINDOW_DAYS` in config; the offer appears only in steps 2–3 and only after the owner approves the message | Fixed |
| 42 | CA / MSME law | Medium | A friendly reminder could list nothing when only paid-late invoices exist | Already prevented: interest-only buyers start at the claim letter and the critic rejects an empty reminder (finding #10) | Fixed |
| 43 | CA / MSME law | Medium | For invoices *not* covered by the Act, an unwritten credit period is used for the due date | Deliberate: uncovered invoices are commercial reminders only (no statutory claims), so the agreed terms are the best basis; marked "not covered" in every view | Accepted |
| 44 | CA / MSME law | Low | Paid-late "days late" uses the last payment date | Display only; interest uses the exact payment schedule | Accepted |
| 45 | Product manager | High | Buyer names/segments inserted into HTML without escaping | `html.escape` on every buyer field in the dashboard and queue | Fixed |
| 46 | Product manager | High | ODR pack could be recommended when the legal-notice date is unknown | An unknown date counts as "notice period still running". Regression test added | Fixed |
| 47 | Product manager | Medium | Retry on a paused case did nothing | Retry now asks for a fresh draft (resume with regenerate) | Fixed |
| 48 | Product manager | Medium | Broken-promise rule was dead code that hid the intent | Simplified to "move up one step", with a comment | Fixed |
| 49 | Product manager | Low | On-hold card assumed a label key | Safe lookup with a fallback | Fixed |
| 50 | Security | High | Buyer identity came from the spreadsheet row number: re-sorting the sheet would attach history and promises to the wrong buyer | Stable id: Buyer ID, else derived from the party name. Regression test re-sorts the sheet | Fixed |
| 51 | Security | High | Settings crashed with no business profile | Blank profile form with a prompt to set it up | Fixed |
| 52 | Security | Medium | "Reset demo" wiped everything with one click | Confirmation checkbox, plus a backup of the previous database | Fixed |
| 53 | Security | Medium | Receipts of a rejected bill vanished from the report | Receipts removed only after the bill validates. Regression test added | Fixed |
| 54 | Security | Medium | A blank "Company" cell meant "not a company" | Blank defaults to company (the common case). Regression test added | Fixed |
| 55 | Security | Low | Store re-ran the schema on every query | Schema runs once per database | Fixed |

## How each persona reviewed

- **AI engineer:** read every node and the routing; ran the agent on all demo buyers and read the traces; killed the network and the AI (offline mode) to test fallbacks; checked cost per call.
- **CA / MSME-law specialist:** compared every rule with the Gazette text (s.2(b), s.15–18, s.23) and the Income-tax Act 2025 s.37; hand-checked interest examples; read every template letter as if signing it.
- **Product manager:** walked the owner's Monday routine end to end (prepare → review → approve → log replies → next week); checked that each screen answers "what do I do now?".
- **UX designer:** reviewed every page in the browser (screenshots); hierarchy, colour meaning, Indian number formats, empty states.
- **Security reviewer:** looked for secrets in files, raw HTML rendering, untrusted text in prompts, upload handling and SQL.


## Round 3: senior UX designer review of the product UI (Dec 2026)

A separate reviewer acted as a senior B2B product designer for non-technical MSME owners and reviewed screenshots plus code. **12 findings (6 high, 5 medium, 1 low): all 12 fixed.**

Highlights:
- one primary action on Home;
- a single "4/4 safety checks passed" chip;
- consistent step names;
- a confirmation before legal and ODR steps;
- a summary bar and clear dates on the Pipeline;
- grouped navigation.

Each finding is listed with its fix in BUILD_JOURNAL Step 5.16.

## Round 4: AI expert reviewers on the new workflow code (27 Dec 2026)

The four personas reviewed the code added since round 3: the workflow routing, advocate desk, source viewer, notifications, theme switch and demo seed. A click-everything robot (`tools/click_everything.py`) also clicked **59 buttons with 0 failures**.

| # | Reviewer | Severity | Finding | Decision | Status |
|---|---|---|---|---|---|
| 56 | AI engineer | High | An advocate's edits were delivered without re-checking the claim | Signing is blocked unless the notice still carries the approved total and every invoice number | Fixed |
| 57 | AI engineer | Medium | Approving after a failed owner edit reached the outbox guard and crashed the case | Approve re-runs the checks and returns to the owner with the issues | Fixed (test) |
| 58 | AI engineer | Medium | A failed ODR pack was still routed to "ready to file" without a pack | The pack failure is now a retryable error; nothing is recorded | Fixed |
| 59 | AI engineer | Medium | Signing removed any body line starting with "draft" | Only the upper-case `DRAFT -` banner is removed | Fixed (test) |
| 60 | AI engineer | Medium | Demo seed: B19 paid amount summed all historical payments | Seed data only; the invoices are paid in the ledger and the amount matches both invoices | Accepted |
| 61 | AI engineer | Low | An overpayment is silently capped at the overdue total | Rare in practice; the excess is visible in Tally and is out of scope for the demo | Accepted |
| 62 | CA specialist | Medium | Who may approve an interest-waiver offer? | Every letter is approved by the owner (the person entitled to waive); it is shown in the letter before approval | Accepted |
| 63 | CA specialist | Medium | The legal-notice template could say more (MSME-1 disclosure etc.) | The advocate reviews and edits every notice on the desk before signing | Accepted |
| 64 | CA specialist | Low | `resolve()` returned any absolute path | Stored paths are now confined to the runtime folder | Fixed (test) |
| 65 | CA specialist | Low | Highlight-position sidecar could be missing if the cache was half-deleted | The cache is regenerated on reset; at worst the viewer opens at the page top | Accepted |
| 66 | CA specialist | Low | Unicode PDF font path is macOS-specific | Falls back to Helvetica with "Rs." elsewhere; documented | Accepted |
| 67 | Product manager | High | "Paid this month" was fixed to December 2026 | Uses today's month | Fixed |
| 68 | Product manager | High | The approve path's routing after a legal confirmation | Verified by the click robot and the browser: confirm → advocate or ODR queue | Fixed (verified) |
| 69 | Product manager | High | The tax-note recipient shown vs used | Both use the finance e-mail for step 3; verified in the delivered .eml | Fixed (verified) |
| 70 | Product manager | Medium | Time-barred invoices are still part of the claim | A clear warning tells the owner to check with the advocate first; excluding them is a legal judgement | Accepted |
| 71 | Product manager | Medium | Snippet clean-up could drop text before a colon | Only for quoted previews; the full passage is in the source viewer | Accepted |
| 72 | Product manager | Medium | Library "Open" shows the first indexed passage of a web source | Labelled "Relevant section" (the section DuesPilot uses), not "cited" | Accepted |
| 73 | Product manager | Low | Retry could duplicate a case | `upsert_case` is keyed by case id, so a retry updates the same case | Accepted |
| 74 | Security reviewer | High | The advocate checklist matched a hard-coded invoice prefix | Generic check; and signing now verifies the invoice numbers themselves | Fixed |
| 75 | Security reviewer | High | Sign & issue did not re-validate the claim | Same guard as #56 | Fixed |
| 76 | Security reviewer | Medium | Notice reference numbers could collide | Sequential numbers `LN/2026/0001…` | Fixed |
| 77 | Security reviewer | Medium | "Paid" records the buyer's whole overdue balance | Intended: the button shows the exact amount; "Part paid" exists for partial receipts | Accepted |
| 78 | Security reviewer | Medium | The failure message during drafting was unclear | It now shows the reason and points to Retry | Fixed |
| 79 | Security reviewer | Medium | Upload replaces the ledger before drafting, with no single transaction | The ledger replace is atomic; drafting failures leave retryable cases | Accepted |
| 80 | Security reviewer | Low | Every reset overwrites the single backup | Demo-only behaviour; documented | Accepted |
