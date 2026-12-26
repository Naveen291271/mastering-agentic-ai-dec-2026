# DuesPilot: build journal 📒

*A plain-English log of how this project was built, step by step. Every step says what was done, what was checked, what changed (v1 → v2), and why. Technical words are explained the first time they appear (look for 💡).*

**How to use this file in a demo:** each step has a **"🎤 Say it like this"** line, a short way to explain that step out loud.

---

## Step 0: Choosing the idea (24–26 Dec 2026)

**What happened**
1. I asked Claude for Week 3 ideas that are **unique**, have **clear business value**, and could **make money**.
2. **v1 ideas** included Fine Print Watchdog (extends Week 2), an Instagram content agent, and a seller money-back agent.
3. **Check:** I pushed for more certainty. Claude researched the web (public sources only) and looked at what **earlier cohorts** built for Week 3 on GitHub: a release-content agent, an AML narrative agent, a finance analyst agent and a meeting assistant.
4. **What earlier cohorts taught us:** winners pick a **narrow, real problem**, let **code compute the numbers** and the **AI do the writing**, add a **human approval gate**, and use **realistic fake data**.
5. **v2 shortlist (top 5):** MSME Payment Recovery, Seller Money-Back, Insurance Deduction Fighter, Drug-Safety Literature Watch, Fine Print Watchdog.
6. **Competitor check on MSME Payment Recovery:** Recordent, AI Accountant, Swipe and the reminders built into Tally/Zoho already exist. So we narrowed **what is truly new**:
   - the legal interest calculated exactly;
   - the buyer's tax-deduction lever;
   - an AI that picks the next step for each buyer;
   - an automatic ODR complaint pack.
7. **Decision:** MSME Payment Recovery → product name **DuesPilot**.

💡 **MSME** = Micro, Small & Medium Enterprise. In India, small businesses registered on the government's **Udyam** portal.
💡 **ODR portal** = the government's Online Dispute Resolution website, where a small business can file a complaint against a buyer who hasn't paid.

🎤 **Say it like this:** *"I didn't start with the first idea. I made Claude research the market and past cohorts' projects, checked the competitors honestly, and picked the problem with the biggest proven pain, ₹8.1 lakh crore stuck in late payments, where the law already helps small businesses but nobody uses it well."*

---

## Step 1: Getting the tools ready (25–26 Dec)

**What happened**
- Redeemed the course **OpenRouter $10 credit** (promo code from Tanish's email).
- Created free accounts with the course Gmail: **LangSmith**, **Langfuse**, **Context.dev**.
- Found out from Discord that **Nebius was "an error in the handout"** (Tanish, 19 Dec), so it isn't needed.
- **Safety rule:** no card details anywhere and no payments. OpenRouter has no card, so it can never charge more than the $10 credit.
- Created a **LangSmith API key** and saved all keys into the project's `.env` file. Keys are never shown in chat and never pushed to GitHub.
- OpenRouter asked for an email **one-time code** to make a second key. Claude doesn't type one-time codes, so we reused the existing key instead.

💡 **API key** = a secret password that lets our code use a service (like a house key for software).
💡 **`.env` file** = a private file on the laptop that holds the API keys. It's listed in `.gitignore`, so git never uploads it.
💡 **OpenRouter** = one website that gives access to many AI models (DeepSeek, GPT, Llama…) through one API key.
💡 **LangSmith** = a "flight recorder" for AI agents: it records every step the agent took so you can replay and debug it.

🎤 **Say it like this:** *"Everything runs on course credits and free tiers. Not a single rupee of my own money."*

---

## Step 2: Choosing the AI model (26 Dec)

**What happened**
- Claude listed OpenRouter models that support **tools** and **structured output**, sorted by price.
- **Picked:** `deepseek/deepseek-v4.1-flash`, at about $0.05 per million input words-pieces. One agent call costs about $0.0003, so $10 is enough for about 30,000 calls.
- **Fallback:** a free model, used if the paid one fails.
- **Budget guard:** our code stops paid calls at $6.

💡 **Token** = a small piece of a word (about ¾ of a word). AI models charge per token.
💡 **Tools (function calling)** = the AI can ask our code to run a function, e.g. "calculate interest for invoice INV-104".
💡 **Structured output** = the AI replies in an exact format (JSON) our code can read, not free text.

🎤 **Say it like this:** *"Cheap, reliable model for the agent, a free model as backup, and a hard budget stop, so the project can never run out of money halfway."*

---

## Step 3: Checking the law (26 Dec)

**What happened.** Before planning, Claude checked the rules against **official public sources**:

| Rule | Source | Result |
|---|---|---|
| Buyer must pay a micro/small supplier within the agreed period, **max 45 days** (15 days if nothing was agreed) | MSMED Act 2006, s.15 | ✅ |
| Late payment → **compound interest, monthly rests, at 3× the RBI Bank Rate** | MSMED Act, s.16 | ✅ |
| Buyer **loses the income-tax deduction** until it pays | **Income-tax Act 2025, s.37(2)(g)** (was s.43B(h) of the 1961 Act; the new Act started 1 Apr 2026) | ✅ (section number updated!) |
| Current **Bank Rate** | RBI, 4 Dec 2026 | **6.25%** |
| Not covered: medium enterprises, traders, invoices from before Udyam registration | MSMED Act + MSME notification (2 Jul 2021) + Supreme Court cases | ✅ |

💡 **Compound interest with monthly rests** = each month, the interest is added to the amount owed, and next month's interest is calculated on the bigger total.
💡 **RBI Bank Rate** = an interest rate published by the Reserve Bank of India. The MSME law uses 3× this rate.

🎤 **Say it like this:** *"The law moved under our feet: the Income-tax Act was replaced in April 2026, so section 43B(h) is now 37(2)(g). We caught that by checking official sources before writing any code."*

---

## Step 4: The plan, v1 → expert review → v2 (26 Dec)

**What happened**
1. **v1 plan:**
   - the one-liner (in the course's format);
   - the agent framework (goal, steps, tools, memory, never-do list, human approval, error handling, success measure);
   - architecture, data, evals, UI and a self-review gate.
2. **Expert review:** Claude reviewed its own plan as four experts. Each one found real problems.

| Expert persona | What they found in v1 | What changed in v2 |
|---|---|---|
| 🛠️ **AI engineer** | Running all buyers in parallel *and* pausing for approval inside that is fragile | **One agent "thread" per buyer.** Each pauses safely for approval and can resume even after a restart |
| 🛠️ AI engineer | If the AI alone picks the next step, it's hard to test and explain | **Rules decide the allowed steps; the AI picks within them.** A guard blocks anything else |
| 🛠️ AI engineer | Tests would cost money by calling the AI | A **fake AI** for tests, so the tests run free |
| 📦 **Product manager** | No weekly habit for the owner | A **Weekly cycle**: upload ledger → prepare follow-ups → approve in about 10 minutes |
| 📦 Product manager | Owners fear upsetting big customers | A **"Strategic buyer: keep gentle"** setting |
| 📦 Product manager | Interest works better as leverage than as a demand | A **"waive interest if paid by date X"** offer |
| ⚖️ **CA / MSME-law expert** | Acceptance rules were vague | Exact **deemed-acceptance** rules (no objection in 15 days → the delivery date counts) |
| ⚖️ CA / MSME-law expert | Registration timing missing | Covered only if **Udyam registration came before the supply** |
| ⚖️ CA / MSME-law expert | Very old dues | Flagged as **possibly time-barred (over 3 years)** |
| 🎨 **UX designer** | Agents feel like black boxes | A **live "agent steps" panel** and a **"show calculation"** button for every ₹ |

3. **v2 = final plan** (in `PLAN.md`, section 14). I reviewed v2 and approved it.

💡 **Thread (LangGraph)** = one saved conversation or run of the agent. Like a separate case file per buyer that can be paused and picked up later.
💡 **Human-in-the-loop (HITL)** = the agent stops and waits for a person to approve before doing anything risky (here: before any message is "sent").

🎤 **Say it like this:** *"I asked Claude to plan in plan mode, then to review its own plan as four experts: an AI engineer, a product manager, a CA who knows MSME law, and a UX designer. They found real gaps, like the agent being able to skip escalation steps, and owners being afraid of upsetting key customers. Version 2 fixed all of those, I reviewed it, and only then did we start coding."*

---

## Step 5: Building (in progress)

### 5.1 Project scaffold
💡 **Scaffold** = the empty skeleton of a project: folders, config files and the list of libraries, before any real code. *Example: like building the frame and rooms of a house before adding furniture.*

- Created the folders (`duespilot/` = the code, `app/` = the screens, `data/`, `evals/`, `tests/`, `docs/`) and `pyproject.toml`.
- Installed the libraries with **uv**.

💡 **pyproject.toml** = the project's "ingredients list": the libraries it needs and their versions.
💡 **uv** = a fast tool that installs Python libraries and keeps each project's libraries separate.

### 5.2 The deterministic core (rules, interest, ladder)
💡 **Deterministic** = always gives the same answer for the same input. Plain code, no AI. *Example: a calculator.* We use it for anything that must be exactly right (dates, money, legal eligibility).

| File | What it does | Example |
|---|---|---|
| `rules.py` | Decides whether the law protects an invoice, and from which date | "Supplied before your Udyam registration → not protected" |
| `interest.py` | Statutory interest: compound, monthly rests, 3× the Bank Rate, part payments, rate changes | ₹1,00,000 overdue for Jan–Feb 2026 → ₹2,684.86 |
| `ladder.py` | Which follow-up step is *allowed* this week | "Last step was a friendly reminder → next can only be firm, no skipping" |

**Check:** we compared the interest calculator with a hand calculation. **Both gave ₹2,684.86**, matching to the paisa.

💡 **Monthly rests** = every month, that month's interest is added to the amount on which next month's interest is calculated.

🎤 **Say it like this:** *"The AI never does maths or legal eligibility. Plain code does that, tested against hand calculations. The AI only decides tone and writes the words."*

### 5.3 Realistic fake data (synthetic data)
💡 **Synthetic data** = made-up data that looks and behaves like real data, so we can demo and test without anyone's private information.

- A fictional company, **Sri Lakshmi Packaging Industries** (corrugated boxes, Ambattur, Chennai), with **12 fictional buyers**, **51 invoices** and **28 payments**, in a Tally-style Excel file (sheets: Bills, Receipts, Parties).
- Every tricky case is included on purpose:
  - a **strategic** buyer (Nilgiri);
  - a **broken promise** (Marina);
  - an **open dispute** and a **resolved objection** (Adyar);
  - **60-day terms** capped at 45 (Coimbatore);
  - **paid in full but late** (Madurai);
  - **contacted 3 days ago** (Hosur);
  - **supplies before Udyam registration** (Pondy);
  - **legal notice period running** (Trichy);
  - **ready for ODR** (Salem).

### 5.4 Law texts for the "Ask the Law" tool (RAG)
💡 **RAG (Retrieval-Augmented Generation)** = before the AI writes, we **look up** the relevant text (here: the actual law) and give it to the AI, so it quotes real sections instead of guessing. Same technique as Week 2.

- **v1:** the first copy of the MSMED Act (from dcmsme.gov.in) was blocked by the office network (WARP flagged its security certificate). **We did not bypass the security check.** We downloaded the same official Gazette text from another government site (Delhi Industries Dept).
- **v1 problem:** that PDF is a *scanned image*, so the text came out garbled.
  **v2:** a cleaner official copy was found. It extracted perfectly, including the exact "deemed acceptance" wording.
- **v1 problem:** our text cleaner removed page headers too greedily and **silently deleted most of Section 2** (the definitions).
  **v2:** fixed the cleaning rule. Section 2 came back.
- **v1 problem:** the clause splitter confused "(i) the day of acceptance" (a sub-point) with "clause (i)", which cut the definition in half.
  **v2:** clauses are now read in alphabetical order (a, b, c…), so sub-points stay with their clause.
- **Result:** 25 clean, citable chunks: MSMED Act s.2, 15–24; Income-tax Act 2025 s.37(2)(g); RBI December 2026 policy (Bank Rate 6.25%); RBI/MSME notice on traders; RBI FAQ; PIB note on ODR.
- **Search check:**
  - "What interest can I charge?" → s.16 ranked first ✅
  - "When is an invoice deemed accepted?" → s.2(b) first ✅
  - "Capital of France?" → **refused (not found)** ✅

💡 **Chunk** = one small piece of a document (here: one section of the law), stored so it can be searched.
💡 **Reranker** = a second, more careful model that re-orders the search results by how well they answer the question.
💡 **Gate** = if even the best result scores too low, we say "not found" instead of guessing.

🎤 **Say it like this:** *"The agent quotes the actual Gazette text of the law, and when the law doesn't cover a question, it says so."*

### 5.5 The AI client (one door to the models)
- Every AI call goes through `llm.py`, which adds:
  - **structured output** (JSON);
  - an automatic **repair** if the JSON is broken;
  - **retries**, then a **fallback model**;
  - a **cache** (the same question is never paid for twice);
  - a **budget stop at $6**;
  - **LangSmith tracing**.
- **Check:** the first call cost under $0.001, and repeating it came from the cache for free.

💡 **Cache** = a memory of past answers. Ask the same thing again and you get the saved answer instantly, at no cost.
💡 **Fallback** = a backup plan. If the main model fails, try the next one. If all fail, use a safe pre-written template.

### 5.6 The agent (LangGraph), v1 → v2
💡 **LangGraph** = a library for building an agent as a **flowchart of steps (nodes)** with arrows between them, where each step can be code or AI, and progress is saved after every step.
💡 **Interrupt** = a "pause" node. The agent stops and waits for the owner's decision, then **resumes** from exactly where it stopped, even after a restart.

The flow:
`facts → strategist (AI picks a step within the rules) → law lookup (RAG) → writer (AI drafts) → critic (code checks) → [rewrite once or safe template] → ⏸ owner approval → outbox`

**First end-to-end run (v1): 3 real problems found**

| # | Problem in v1 | Cause | Fix (v2) |
|---|---|---|---|
| 1 | Most AI drafts fell back to the template | DeepSeek "thinks" first (reasoning tokens), which used up the output limit before the answer (`LengthFinishReasonError`) | Reasoning effort set to "low" and hidden; bigger output limit. **All 3 test drafts then passed the checks on the first attempt** (about $0.001 each) |
| 2 | Madurai (paid everything, but late) got a "friendly reminder" saying **₹0 outstanding** | The ladder treated "interest only" like a normal overdue case | New rule: when only interest is due, the first message **is the interest claim**, and the AI can't pick the friendly step. The critic also rejects a friendly reminder with nothing to ask for |
| 3 | Paid-late invoices showed as "₹0 outstanding" | Template wording | Now reads "paid on 25 Sep 2026, 73 days after the due date; statutory interest ₹6,517" |
| 4 | (found in code review) The tax note could have gone to the wrong email address | An operator-precedence bug in one line of Python | Brackets added: the tax note goes to the finance email, everything else to the contact |

💡 **Critic** = a checker that reviews each draft before the owner sees it: every ₹ figure must match the calculator, only allowed law sections, no threats, the right content for the step.

🎤 **Say it like this:** *"The first full run looked fine on the surface, but the trace showed the AI was silently failing and the safe template was covering for it. Because every step is logged, we found the real cause in minutes: the model's hidden 'thinking' was eating its output budget. That's why I built tracing and fallbacks in from day one."*

### 5.7 The UI (Streamlit)
💡 **Streamlit** = a Python library that turns a script into a web app (buttons, tables, charts) without writing HTML.

- **8 screens:** Dashboard · Action queue · Invoices · Buyers · Ask the law · ODR packs · Outbox & audit · Settings.
- **Design choices:** a teal "hero" header, KPI cards, ₹ in Indian format (₹13,08,620), colour meanings (red = overdue, amber = paid late, purple = disputed, grey = not covered), a live **agent steps** panel, and a "show calculation" popover for every interest figure.
- **Checked in the browser:** clicked "Prepare this week's follow-ups" → 8 drafts → opened the queue → **approved Kaveri's legal notice**. The agent resumed from its pause, and the notice was saved as a draft for the advocate (not sent).
- **Fixes from the browser test (v1 → v2):**
  - the chart axis said "₹3M", so it now says "₹10L" (lakhs, which Indian owners use);
  - the ODR PDF crashed ("not enough horizontal space"), so it was fixed and now builds before anything is recorded;
  - em-dashes printed as "?" in the PDF, so they are now normalised;
  - preparing was slow (about 25 seconds per buyer, one at a time), so it now runs 3 buyers in parallel.

### 5.8 Tests
💡 **Automated test** = a small program that checks the code does what it should, every time you change something. *Example: "a 60-day contract must be capped at 45 days".*
💡 **Offline mode** = tests run with the AI switched off (safe templates), so they are **free and give the same result every time**.

- **48 tests:** rules, interest, ladder, critic, ledger validation, law-search fallback, the human-approval gate (including **resuming after a simulated app restart**), skip and edit paths, ODR pack, and every UI page plus a full click-through (Prepare → Approve).
- **Result:** 48/48 pass in about 3 seconds.

### 5.9 Evaluations (evals)
💡 **Eval** = a labelled exam for the system. We know the right answer for each case and measure how often the system gets it.
💡 **Oracle** = a second, independent calculator written from the law text with a different method. If both agree on hundreds of random cases, we trust the numbers.
💡 **Held-out set** = exam questions we **never** looked at while tuning, to check we didn't just "memorise" the practice questions.

| Suite | What it checks | Result |
|---|---|---|
| Eligibility & due dates | 60 random invoices vs the oracle + 12 hand-checked cases | **100%** (72/72) |
| Statutory interest | 40 random cases vs a day-by-day oracle (±₹1) + 2 hand calculations | **100%** (42/42) |
| Escalation ladder | 40 hand-labelled situations from the policy table | **100%** (40/40) |
| Law retrieval (Pinecone) | 24 real questions + 8 off-topic ones that must be refused | v1 87.5% → v2 93.8% → **v3 100%** |
| Law retrieval (offline fallback) | Same 32 questions without Pinecone | v1 65.6% → **v2 100%** |
| Held-out law questions | 16 new questions, never used for tuning | see EVALS.md |
| Robustness | Bad files, AI down, Pinecone down, budget reached | **100%** (10/10) |
| AI message drafts | 40 drafts → code critic → **independent AI judge** (a different model) | see EVALS.md |

**How retrieval went from 87.5% to 100% (v1 → v3):**
1. **v1:** the "not found" gate was too strict. Real questions like "can we agree on 90 days credit?" were refused.
   **Fix:** we looked at the actual scores (real questions ≥ 0.012, off-topic ≤ 0.012) and set the gate to **0.010** based on that data.
2. **v2:** "Where can I file a case?" still missed s.18, because the law says "make a reference to the Facilitation Council", not "file a case".
   **Fix:** **query rewriting**, which adds the law's own words to plain-English questions, plus **hybrid search** (keyword + meaning).
3. **v3:** the rewrite then wrongly matched "late filing of GSTR-3B" to delayed payments.
   **Fix:** rewrite only questions that are actually about delayed payments.

💡 **Query rewriting** = turning the user's everyday words into the words the documents use, before searching.
💡 **Hybrid search** = combining keyword search (exact words) with meaning search (similar ideas).

🎤 **Say it like this:** *"Numbers and law are tested against an independent second implementation: 100% agreement on 114 cases. For the AI parts, an independent model judges every draft. And I kept a held-out question set so the retrieval score isn't just memorisation."*

### 5.10 Expert reviews (personas)
💡 **Persona review** = reviewing the work as a specific expert would, e.g. a CA checks the legal wording and a UX designer checks the screens.

- **Five personas** reviewed the finished build: AI engineer, CA / MSME-law specialist, product manager, UX designer and security reviewer.
- **32 findings:** 26 fixed, 6 accepted as documented trade-offs (see `docs/REVIEWS.md`). Examples:
  - **CA:** the legal notice lacked "without prejudice to our other rights", so it was added.
  - **AI engineer:** a hung network call could freeze the app, so a 25-second timeout with fallback was added. The outbox could record a message twice on retry, so it now records each message once.
  - **Security:** buyer replies go into AI prompts, so they are now quoted as untrusted text. The critic and the human approval also block bad output.
  - **PM:** "approve all" was deliberately **not** added, because reading each message is the safety feature.

🎤 **Say it like this:** *"After building, I had the work reviewed by five expert personas. They found 32 issues, from a missing legal phrase to a network call that could freeze the app. 26 were fixed and 6 are documented trade-offs."*

### 5.11 A real-world limit: the free reranker quota ran out
- **What happened:** during the full eval, Pinecone said *"You've reached the rerank request limit (500) for bge-reranker-v2-m3 for the current month."* Week 2 plus today's tuning had used up the free monthly quota. Worse, our code **retried** each failed call 4 times with waits, so the eval crawled.
- **We did not upgrade** (that costs money). Instead:
  1. **Fallback chain:** use Pinecone's other free reranker (`pinecone-rerank-v0`) first, then `bge`, and if both run out, our local keyword search (already 100% on the tuned set).
  2. **Re-tuned its gate on data:** real questions scored ≥ 0.0026 and off-topic ones ≤ 0.0003, so the gate is 0.0005, a clean gap.
  3. **Never retry a quota error.** The model is marked "exhausted for this month" and skipped.
  4. **Disk cache:** the same question never spends quota twice.

💡 **Quota** = a usage allowance on a free plan (here: 500 rerank calls per month per model).
💡 **Rate limit / 429** = the service saying "too many requests, slow down" (or, here, "you've used your allowance").

🎤 **Say it like this:** *"Halfway through testing, the free reranker quota ran out. Instead of paying, I added a fallback chain, a cache, and smarter error handling, which is exactly the kind of failure a production agent has to survive."*

### 5.12 The AI judge was wrong, not the drafts (judge v1 → v2)
💡 **LLM-as-judge** = using one AI model to grade another AI's work. Cheap and fast, but only as good as the instructions and facts you give the judge.

- **Run 1 (judge v1 = GPT-5 nano, given only the numbers):** only **37.5%** of drafts passed, yet **100% passed our code critic**. So which was right?
- **We read the judge's reasons**, and most were wrong:
  - it claimed MSMED s.16 is *"simple interest"*, but the Act literally says **"compound interest with monthly rests"**;
  - it penalised ₹35,616 versus ₹35,615.85, though rounding to whole rupees is our design;
  - it said friendly reminders "should include interest", though step 1 deliberately doesn't.
- **Lesson:** a judge must see the **same ground truth** as the writer. Otherwise it grades from its own (wrong) memory.
- **Judge v2:** given the same law text, step rules and display rules; and a stronger model from a **different family** than the writer (Claude Haiku 5.5 judging DeepSeek's drafts).
- **We kept both results** (`evals/results/run1_judge_v1.json`), so the change is transparent.

🎤 **Say it like this:** *"My first AI judge failed 62% of the drafts. When I read why, the judge was wrong: it thought the law said simple interest. So I gave the judge the actual law text, just like the writer gets, and switched to a stronger model from a different family. I kept both results so anyone can see what changed."*

### 5.13 Round 2 reviews: AI reviewer personas inside the self-review agent
- The self-review agent sent the key code files to **four AI reviewer personas** (AI engineer, CA, PM, security), run by Claude Haiku, a different model from the writer.
- **22 findings**, and several were real **High** issues we had missed:
  - an owner's *edit* could skip the safety checker;
  - buyer names were inserted into HTML without escaping;
  - the ODR step could happen if the notice date was missing;
  - buyer identity came from the spreadsheet row number, so re-sorting the sheet would mix up buyers' histories.
- **All real ones fixed, each with a regression test.** One was rejected with evidence: the "unverified tax citations" are verified in our law corpus; the reviewer just couldn't see it.
- **Tests:** 48 → **54**, all passing.

💡 **Regression test** = a test added after fixing a bug, so the same bug can never quietly come back.

🎤 **Say it like this:** *"Human-style persona reviews found 33 issues; then AI reviewer personas found 22 more, including a real one where an owner's edit could bypass the safety checker. Every real finding has a fix and a test."*

### 5.14 Final self-review score: 99.7 / 100 ✅
💡 **Production readiness** = would this survive real users: tested, safe, explainable, documented, fails gracefully?

| Part of the score | Weight | Result |
|---|---|---|
| Tests | 15 | 54/54 pass |
| Coverage of core modules | 10 | rules 99%, interest 98%, ladder 96%, ledger 90%, templates 95%, critic 84% |
| Lint · secrets | 5 · 5 | 0 findings · no keys in files, `.env` gitignored |
| Deterministic evals | 15 | 100% |
| Retrieval evals | 10 | 97% tuned · 100% offline · **81% held-out** (the only gap, kept honest) |
| Robustness | 5 | 10/10 |
| AI drafts | 15 | 40/40 |
| UI smoke tests | 10 | all 8 pages + full approve flow |
| Docs | 5 | 8/8 |
| Review findings | 5 | 0 open high/medium |

**Why the held-out score is 81%, not 100%:** three new questions phrased in everyday words ("how much extra can I ask for?") weren't matched to the right section. We **did not tune on them**; that would make the number meaningless. Next step: a larger synonym list built from real owner questions, then a *fresh* held-out set.

**Cost of the whole build plus every eval run:** about **$0.10** of the $10 course credit.

🎤 **Say it like this:** *"The self-review agent scores the project like a production gate: tests, coverage, lint, secrets, evals, UI checks, docs and open review findings. It scores 99.7 out of 100. The one gap I left visible on purpose is the held-out retrieval score, because tuning on your test set is cheating."*

## Step 5.15: Making it a real working workflow (your request)
**What you asked:** "I need to upload a document, see the letter, click, and it should route to some other queue: a proper working workflow."

- **v1:** approving only recorded the message ("simulated send"). Nothing went anywhere, and there was no next queue.
- **v2:**
  1. **Step 1 · Upload ledger** page: drop the Tally Excel (or load the sample). Every row is checked, problems are listed, then **Load**.
  2. **Approve routes the letter:**
     - reminders and tax notes are **delivered to a local mailbox**: a real email file (`.eml`, opens in Apple Mail) with a **PDF letter on letterhead** attached;
     - legal notices go to a **With advocate** queue, where the advocate approves and sends (the DRAFT line is removed) or returns it;
     - ODR packs go to **Ready to file**, then **Filed** once the reference is entered.
  3. **Step 4 · Track** page: queues for *With advocate · Sent · Promised · Disputed · ODR ready · Filed · Paid*. **💰 Paid** records the payment on the oldest invoices first, and the **dashboard numbers drop**.
  4. **Mailbox** page: every delivered email, with downloads.
- **Checked in the browser:**
  - uploaded the Excel (51 invoices) → prepared 8 drafts;
  - approved Nilgiri → mailbox; approved Kaveri → advocate queue → advocate approved → mailbox;
  - logged Nilgiri "Paid" → overdue fell from ₹91.97 lakh to ₹74.91 lakh, and "received this month" rose by ₹17.05 lakh.
- **Bugs found and fixed while testing:**
  - the advocate approval kept the DRAFT line when nothing was edited;
  - a part payment wiped an earlier promise from memory;
  - the PDF footer spilled onto a blank second page;
  - the notice's address block was printed twice;
  - Arial Unicode has no ₹ glyph, so PDF letters print "Rs.".
- **Tests:** 54 → **60** (6 new end-to-end workflow tests).

💡 **Queue** = a list of items waiting for the same next action (like an inbox tray: "waiting for advocate", "waiting for reply").
💡 **.eml file** = the standard file format for one email. Double-click it and your mail app opens it, attachments included.
💡 **Routing** = deciding which queue an item goes to next, based on its type (reminder, notice, ODR pack).

🎤 **Say it like this:** *"Approving isn't the end. Reminders are delivered as real emails with a PDF letter, legal notices go to my advocate's queue first, ODR packs go to 'ready to file', and when a buyer pays I log it and the dashboard updates. It's a complete loop, demo-safe because delivery goes to a local mailbox."*

## Step 5.16: From prototype to "3 months later" product (your request)
**What you asked:** "Build it as if a full team spent 3 months on it: realistic data already in the app, letters waiting for my approval, every scenario covered, AI clearly visible, minimal clicks, a proper UI reviewed by a UX expert, and the flow must never break."

- **v1:** 13 sidebar tabs named after steps ("1 · Upload", "2 · Prepare"…). It opened empty, so you had to run everything before seeing anything, and approval cards were long forms.
- **v2:**
  1. **A business mid-week, out of the box.** 7 new buyers (B13–B19). `data/build_demo_seed.py` uses the **real agent** to:
     - act on earlier dates: paid, filed, disputed, promised, awaiting reply, with advocate, ODR to file;
     - then draft this week's letters.

     Everything is saved as a snapshot, so opening the app (or **Settings → Reset**) restores it instantly, with **no AI cost**.

     **9 letters wait for approval and cover every step:** friendly, firm, tax note, legal notice, ODR, interest-only, strategic buyer with a waiver offer, broken promise, and a possibly time-barred invoice.
  2. **New product UI.** Top navigation with 8 pages: **Home · Approvals (9) · Pipeline · Buyers · Invoices · Ask the law · Activity · Settings**.
     - **Approvals** is a two-pane inbox. The letter is shown on letterhead with a purple **✨ AI-drafted** badge, **4 green safety checks**, and a *"Why the AI chose this step"* box.
     - **Approve** moves straight to the next letter.
     - **✨ Rewrite with AI** offers one-click Shorter / Warmer / Firmer.
  3. **Pipeline board.** One column per stage. Each card's button says what to do ("Review notice", "Log reply", "File ODR case") and opens a dialog. Every action moves the card to the next column.
  4. **Upload is one step:** upload → the AI drafts → you land in Approvals.
- **Tested by clicking every flow in the browser:**
  - approve → advocate → delivered;
  - ODR → filed;
  - paid → closed;
  - upload → AI run → approvals;
  - AI rewrite.
- **Bugs found while clicking and fixed:**
  - the rewrite popover closed when you picked an option;
  - the "Recent activity" section crashed (wrong column name);
  - parallel drafting hit "database is locked" (fixed with WAL mode, a busy timeout and a retry);
  - main-button text had low contrast;
  - activity dates mixed real and demo time.
- **UX expert review:** a separate senior-designer reviewer critiqued the screenshots and code and gave 12 fixes. All were applied:
  1. Home has one clear main button: **"✨ Review 9 AI-drafted letters"**. Re-running the AI is now secondary.
  2. Attention tiles have specific links ("Review notice →", "File ODR case →").
  3. The AI badge says *"✨ AI-drafted · checked by DuesPilot"*; the model name is in the tooltip.
  4. The 4 safety chips became one: *"🛡️ 4/4 safety checks passed"*.
  5. One name per step everywhere ("ODR filing pack", "Legal notice").
  6. **Legal notices and ODR filings ask "Continue?" once**, because they are the steps you can't undo. Reminders stay one click.
  7. Short inbox lines (₹18.3L · 181d late).
  8. The Pipeline gets a summary bar (*need you now · in progress · paid this month*) and short "Next: …" column notes.
  9. Card dates say what happened ("Sent 23 Dec", "Filed 21 Dec", "Received ₹5,33,360 of ₹5,43,683").
  10. Buyers: a tidier table, and "—" instead of an alarming "None".
  11. Navigation is grouped: Home · Approvals · Pipeline · Buyers · Ask the law · **More ▾** (Invoices, Activity, Settings).
  12. Plainer copy and a neutral demo strip.

💡 **Seed / snapshot** = a saved copy of the app's data at a moment in time. Restoring it gives everyone the same starting point, like a save-game.
💡 **Inbox pattern** = a list on the left and a detail view on the right, like email. You can process many items without leaving the page.
💡 **Kanban board** = columns for each stage; a card moves right as work progresses.

🎤 **Say it like this:** *"When I open DuesPilot on Monday, nine AI-drafted letters are already waiting, each with the reason for the step, the legal checks it passed, and where it goes when I approve. One click each. The pipeline shows everything after approval, from my advocate's desk to the ODR portal to money received."*

## Step 5.17: Real advocate desk, "Follow-ups", and a visual redesign (your feedback)
**What you said:** "'Pipeline' isn't the right name, the advocate review doesn't look real, and make it beautiful and visually engaging."

- **Pipeline → Follow-ups**, because that's how an owner thinks about it: who have I followed up with, and what happened.
- **v1 advocate review:** a text box and an "Approve" button.
- **v2 advocate review: a real legal desk.**
  1. A profile card for the counsel (fictional *Adv. R. Srinivasan, Srinivasan & Associates*, enrolment number) and a review deadline ("received 24 Dec · review due 27 Dec").
  2. The notice on a legal letterhead with a **notice reference number** (LN/SLP/2026/…) and a *"Pending counsel signature"* stamp.
  3. An auto-checked **review checklist**:
     - Udyam number quoted;
     - invoices and due dates listed;
     - s.16 interest claimed;
     - 15-day demand stated;
     - s.18 next step stated;
     - "without prejudice" clause present (it caught one notice missing this).
  4. **Dispatch** by Email + Registered Post A/D, which creates a tracking number.
  5. A **"Sign & issue"** button that only works after counsel ticks *"I have reviewed and authorise"*. The issued notice carries an *"Issued through counsel"* block. Counsel can also **Request changes** with a comment.
- **Visual redesign:**
  - Inter font and soft gradient backgrounds;
  - a **gradient hero** on Home with summary stats;
  - icon cards with progress bars;
  - **buyer avatars**;
  - an **escalation stepper** on every letter (✓ Friendly → ✓ Firm → … → current step), so the owner sees at a glance how far a buyer has gone;
  - board columns with colour headers and hover lift;
  - polished gradient buttons;
  - a dark "AI reasoning" panel;
  - a welcome panel on Ask the law.
- **Bugs found while clicking:**
  - disabled buttons looked clickable (fixed: they turn grey);
  - the DRAFT line survived when a reference number sat above it (fixed, with a new test).
- **Tests: 62.** Self-review score: 99.7.

💡 **Registered Post A/D** = India Post's registered letter with an "acknowledgement due" card the recipient signs. Courts accept it as proof that a legal notice was delivered.
💡 **Stepper** = a row of numbered dots showing progress through fixed stages, like order tracking in a delivery app.

🎤 *"Legal notices don't go out on my word alone. My advocate gets them on a review desk with a checklist, signs, and they go by email and registered post with a tracking number."*

## Step 5.18: Source-of-truth viewer, a real legal assistant, and the final polish (your feedback)
**What you said:**
- "Ask the law looks boring and clumsy."
- "Show the exact page from the document, sliding in from the right with the background greyed out."
- "The top bar looks boring."
- "Make it consistent and production-grade."

- **v1:** citations were expanders with plain text. The chat used the default Streamlit look, and the top bar was a plain list of links.
- **v2:**
  1. **Source drawer.** "View source ↗" slides a panel in from the right over a dimmed page and shows the **actual official file**.
     - For the MSMED Act it shows the Gazette PDF pages, scrolled to the **exact page** with the passage **highlighted in yellow** and a purple marker. A page bar lets you flip through all 11 pages.
     - For web sources (Income-tax Act s.37, RBI, PIB) it shows the saved official page with the passage marked.
     - You can download the original file or open the official website. Close brings you back to the answer.
  2. **Ask the law is now a legal research assistant:**
     - a welcome panel and 4 suggestion cards;
     - chat bubbles;
     - answer cards with numbered citation badges, a quote and page number per source;
     - a side panel listing the 6 official documents, each openable;
     - a "how answers stay trustworthy" panel.
  3. **New top bar:** frosted glass, the current page highlighted with a gradient underline, an alerts bell with a count, and the business profile on the right.
  4. **Consistency pass:** the same icon-card style on every page and calm board columns (white header with one status dot).
- **Engine:** `duespilot/law/sources.py` uses pypdfium2 to find which page each section is on, read the character positions, and draw the highlight. All 25 citations map to their exact place, and a test enforces it.
- **Bugs found while clicking:**
  - the drawer rule targeted a `div`, but Streamlit uses a `section`;
  - the viewer scrolled the whole dialog;
  - the web view started from the site menu;
  - the margin marker covered side notes.
- **Tests: 65.** Self-review score: 99.7.

💡 **Source of truth** = the original official document a statement comes from. If someone doubts the answer, they can see the law itself.
💡 **Drawer** = a panel that slides over the page from one side and closes back to where you were. It suits "peek at a detail" moments.

🎤 *"Every legal answer carries its proof. One click opens the Gazette itself at the exact page, with the section highlighted."*

## Step 5.19: From playful to professional (your feedback)
**What you said:**
- "So many colours, doesn't it look childish?"
- "Go through the whole app, plan, then fix it consistently."
- "Do we need to show the source list on Ask the law?"

- **Diagnosis:**
  1. Emojis were used as icons everywhere.
  2. There was no colour discipline (purple, blue, orange, green, red and indigo all competing).
  3. Card weights and spacing varied from page to page.
- **v2: one design system:**
  - **Colour:** greys plus one brand teal. Colour only carries meaning: **amber = needs you**, **red = overdue, dispute or legal**, **green = paid**. Purple, indigo, blue, glows and gradient text are gone.
  - **Icons:** every emoji became a monochrome Material icon, in buttons, cards, notifications, the board and Ask the law.
  - **Avatars:** neutral grey initials instead of a rainbow. The key-buyer ⭐ became a plain "Key buyer" label.
  - **Board:** column headers are text with a thin status line. The 7 colours became 4 meanings.
  - **Buttons:** solid teal primary (no glow) and quiet white secondary. Legal steps ask "Continue?" inline instead of in a popover.
  - **AI label:** a calm "AI draft" teal outline chip. One "4/4 checks passed" chip.
  - **Hero:** a calm dark-teal panel with dividers instead of glass tiles.
  - **Chart:** one teal scale, with only 180+ days in red. Numbers use aligned (tabular) figures.
  - **Ask the law:** centred, full-width conversation. The always-on source list became a **"View sources"** button. Trust comes from the citations on each answer.
- **Tests: 65.** Self-review score: 99.7.

💡 **Semantic colour** = colour used only to mean something (e.g. red = problem). When every element is colourful, colour stops carrying meaning and the product looks playful.

🎤 *"I designed it like a finance tool: calm greys, one brand colour, and colour only where it tells you something: amber needs you, red is a problem, green is paid."*

## Step 5.20: Light and dark mode (your request)
- **What:** a sun/moon button in the top bar (next to the bell) switches between light and dark. The choice is remembered in the browser; before you choose, the app follows your computer's setting.
- **How:**
  1. Streamlit's own parts (inputs, tables, tabs, dialogs) use two themes defined in `.streamlit/config.toml` (`[theme.light]` and `[theme.dark]`).
  2. All custom styling now uses colour variables (`--surface`, `--ink`, `--line`, `--amber`…). Dark mode swaps the variables, so cards, pills, the board, the inbox and the top bar change together.
  3. Letters and official documents stay white on purpose: they are paper documents. The logo and chart colours switch too.
- **Bug found while testing:** the colour substitution rewrote the light-mode variable definitions themselves, which removed every border in light mode. Fixed.

💡 **CSS variable** = a named colour (like `--surface`) used everywhere instead of a fixed value. Change it in one place and the whole product follows, which is how one switch re-colours the app.

## Step 5.21: Navigation moved to a left sidebar (your request)
- **v1:** a horizontal top bar with a "More" dropdown hiding Invoices, Activity and Settings.
- **v2:** a vertical left sidebar:
  - the logo at the top;
  - **Workspace** (Home, Approvals · 9, Follow-ups, Buyers, Ask the law) and **Records** (Invoices, Activity, Settings), all visible with no hidden dropdown;
  - the current page marked with a teal bar and tint;
  - the business profile card at the bottom.

  The bell and the light/dark switch stay at the top right. Works in both themes.
- **Why it's better:** every section is visible at once, the list can grow without a "More" menu, and the full width is left for content. This is the standard layout for business tools.

## Step 6: What you have now (handoff)

| What | Where |
|---|---|
| The app | `my-work/projects/week-3-msme-payment-recovery/`. Run `uv run streamlit run app/app.py` |
| Plan v1 → v2 with the expert review | `PLAN.md` |
| Architecture | `docs/ARCHITECTURE.md` |
| Evals | `docs/EVALS.md` (re-run: `uv run python -m evals.run_evals`) |
| Self-review | `docs/SELF_REVIEW.md` (re-run: `uv run python -m selfreview.run`) |
| Reviews | `docs/REVIEWS.md` (55 findings) |
| Iterations | `docs/ITERATIONS.md` |
| Vibe-coding prompts (the handout requires these) | `docs/PROMPTS_USED.md` |
| Google Doc source | `docs/SUBMISSION.md` |
| Study guide artifact | "DuesPilot project guide" (claude.ai artifact) + `my-work/study-artifacts/week-3/duespilot-project-guide.html` |
| Demo scripts | `my-work/study-artifacts/week-3/project-week-3-demo-script.md` (5 min) and `…-45-min-deep-dive.md` |

**Left for you (by agreement):** review the UI → git push → record the demo video → create the Google Doc from `SUBMISSION.md` → submit the form (https://forms.gle/BZfSjCf3tBieo6YT7).
