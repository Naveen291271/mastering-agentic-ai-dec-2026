"""Run all evaluation suites and write evals/results/latest.json + docs/EVALS.md.

  uv run python -m evals.run_evals                 # everything (drafts suite uses ~40 AI calls + 40 judge calls, < $0.10)
  uv run python -m evals.run_evals --skip-ai       # deterministic suites only (free)
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from duespilot import config as C

ROOT = Path(__file__).resolve().parent
DS = ROOT / "datasets"
RES = ROOT / "results"
RES.mkdir(exist_ok=True)


def _d(s):
    return date.fromisoformat(s) if s else None


def _inv(raw: dict):
    from duespilot.models import Invoice, Payment

    return Invoice(invoice_no=raw.get("invoice_no", "EV"), buyer_id=raw.get("buyer_id", "BX"), invoice_date=_d(raw["invoice_date"]),
                   delivery_date=_d(raw["delivery_date"]), amount=Decimal(raw["amount"]), written_agreement=raw.get("written_agreement", False),
                   agreed_credit_days=raw.get("agreed_credit_days"), objection_raised_on=_d(raw.get("objection_raised_on")),
                   objection_resolved_on=_d(raw.get("objection_resolved_on")), credit_note_amount=Decimal(raw.get("credit_note_amount", "0")),
                   payments=[Payment(paid_on=_d(p["paid_on"]), amount=Decimal(p["amount"])) for p in raw.get("payments", [])])


def _prof(p: dict):
    from duespilot.models import BusinessProfile

    return BusinessProfile(name="Eval Co", udyam_number="UDYAM-XX-00-0000000", category=p["category"], activity=p["activity"],
                           udyam_registered_on=_d(p["udyam_registered_on"]), city="Chennai", state="TN")


# ---------------- deterministic suites ----------------
def suite_rules() -> dict:
    from duespilot.rules import assess
    from evals.oracle import oracle_assess

    out = {"random": [], "golden": []}
    data = json.loads((DS / "rules_random.json").read_text())
    today = _d(data["today"])
    for c in data["cases"]:
        inv = _inv(c["inv"])
        prof = data["profiles"][c["profile"]]
        a = assess(_prof(prof), inv, today)
        o = oracle_assess({**prof, "udyam_registered_on": _d(prof["udyam_registered_on"])},
                          {"invoice_date": inv.invoice_date, "delivery_date": inv.delivery_date, "amount": inv.amount,
                           "written_agreement": inv.written_agreement, "agreed_credit_days": inv.agreed_credit_days,
                           "objection_raised_on": inv.objection_raised_on, "objection_resolved_on": inv.objection_resolved_on,
                           "credit_note": inv.credit_note_amount, "payments": [(p.paid_on, p.amount) for p in inv.payments]}, today)
        ok = (a.covered == o["covered"] and a.status.value == o["status"] and (o["due_date"] is None or a.due_date == o["due_date"])
              and (o["outstanding"] is None or a.outstanding == o["outstanding"]))
        out["random"].append({"id": c["id"], "ok": ok, "got": [a.covered, a.status.value, str(a.due_date)], "oracle": [o["covered"], o["status"], str(o["due_date"])]})
    data = json.loads((DS / "rules_golden.json").read_text())
    today = _d(data["today"])
    for c in data["cases"]:
        a = assess(_prof(data["profiles"][c["profile"]]), _inv(c["inv"]), today)
        got = {"covered": a.covered, "status": a.status.value, "due_date": str(a.due_date) if a.due_date else None,
               "days_overdue": a.days_overdue, "outstanding": str(int(a.outstanding)) if a.outstanding == int(a.outstanding) else str(a.outstanding)}
        ok = all(str(got[k]) == str(v) for k, v in c["expect"].items())
        out["golden"].append({"id": c["id"], "note": c["note"], "ok": ok, "expect": c["expect"], "got": {k: got[k] for k in c["expect"]}})
    n = len(out["random"]) + len(out["golden"])
    passed = sum(x["ok"] for x in out["random"] + out["golden"])
    return {"name": "Eligibility & due dates", "passed": passed, "total": n, "score": passed / n, "target": 1.0, "detail": out}


def suite_interest() -> dict:
    from duespilot.interest import statutory_interest
    from duespilot.models import Payment
    from evals.oracle import oracle_interest

    data = json.loads((DS / "interest_random.json").read_text())
    rows = []
    for c in data["cases"]:
        pays = [Payment(paid_on=_d(p["paid_on"]), amount=Decimal(p["amount"])) for p in c["payments"]]
        got = statutory_interest(Decimal(c["principal"]), _d(c["from"]), _d(c["to"]), pays).interest
        exp = oracle_interest(Decimal(c["principal"]), _d(c["from"]), _d(c["to"]), [(p.paid_on, p.amount) for p in pays])
        rows.append({"id": c["id"], "ok": abs(got - exp) <= Decimal("1.00"), "got": str(got), "oracle": str(exp)})
    for g in data["golden"]:
        got = statutory_interest(Decimal(g["principal"]), _d(g["from"]), _d(g["to"])).interest
        rows.append({"id": g["id"], "ok": str(got) == g["expect"], "got": str(got), "hand": g["expect"]})
    passed = sum(r["ok"] for r in rows)
    return {"name": "Statutory interest (±₹1 vs independent day-by-day oracle + hand calcs)", "passed": passed, "total": len(rows),
            "score": passed / len(rows), "target": 1.0, "detail": rows}


def suite_ladder() -> dict:
    from duespilot.ladder import BuyerSituation, Step, decide

    data = json.loads((DS / "ladder.json").read_text())
    rows = []
    for c in data["cases"]:
        s = dict(c["situation"])
        s["last_step"] = Step(s["last_step"])
        s["last_step_on"] = _d(s["last_step_on"])
        s["promise_date"] = _d(s["promise_date"])
        d = decide(BuyerSituation(buyer_id="B", as_of=_d(data["today"]), **s))
        got = int(d.recommended) if isinstance(d.recommended, Step) else d.recommended.value
        rows.append({"id": c["id"], "ok": got == c["expect"], "got": got, "expect": c["expect"]})
    passed = sum(r["ok"] for r in rows)
    return {"name": "Escalation ladder (hand-labelled policy cases)", "passed": passed, "total": len(rows), "score": passed / len(rows),
            "target": 0.95, "detail": rows}


def suite_rag(allow_remote: bool, file: str = "rag.json", label: str = "") -> dict:
    from duespilot.law.search import search_law

    rows = []
    for c in json.loads((DS / file).read_text()):
        hits, found = search_law(c["q"], top_n=4, allow_remote=allow_remote)
        cites = [h.cite for h in hits] if found else []
        if c["expect"] is None:
            ok = not found
        else:
            ok = found and any(any(e in ci for ci in cites) for e in c["expect"])
        rows.append({"q": c["q"], "ok": ok, "expect": c["expect"], "top": cites[:4], "found": found,
                     "best": round(hits[0].score, 3) if hits else None})
    ans = [r for r in rows if r["expect"]]
    un = [r for r in rows if not r["expect"]]
    rec = sum(r["ok"] for r in ans) / len(ans)
    ref = sum(r["ok"] for r in un) / len(un)
    return {"name": f"Law retrieval{label} ({'Pinecone + rerank' if allow_remote else 'offline BM25 fallback'})", "passed": sum(r["ok"] for r in rows),
            "total": len(rows), "score": sum(r["ok"] for r in rows) / len(rows), "recall_at_4": rec, "refusal": ref,
            "target": 0.9, "detail": rows}


def suite_robustness() -> dict:
    import io
    import os

    import pandas as pd

    from duespilot.ledger import load_excel

    checks = []

    def ck(name, fn):
        try:
            checks.append({"check": name, "ok": bool(fn())})
        except Exception as e:
            checks.append({"check": name, "ok": False, "error": f"{type(e).__name__}: {e}"})

    def mk(sheets):
        b = io.BytesIO()
        with pd.ExcelWriter(b) as xw:
            for n, rows in sheets.items():
                pd.DataFrame(rows).to_excel(xw, sheet_name=n, index=False)
        b.seek(0)
        return b

    par = [{"Party's Name": "A", "Contact Person": "x", "Email": "x@a.example.in"}]
    ck("non-Excel upload -> friendly fatal message", lambda: not load_excel(io.BytesIO(b"%PDF")).ok)
    ck("missing Parties sheet -> fatal message", lambda: "Parties" in (load_excel(mk({"Bills": [{"a": 1}]})).fatal or ""))
    ck("missing column -> fatal message", lambda: "missing column" in (load_excel(mk({"Bills": [{"Date": 1}], "Parties": par})).fatal or ""))
    ck("unknown party row quarantined", lambda: load_excel(mk({"Bills": [{"Date": "2026-10-01", "Ref. No.": "X1", "Party's Name": "Zed", "Delivery Date": "2026-10-02", "Bill Amount": 10}], "Parties": par})).issues)
    ck("negative amount quarantined", lambda: load_excel(mk({"Bills": [{"Date": "2026-10-01", "Ref. No.": "X1", "Party's Name": "A", "Delivery Date": "2026-10-02", "Bill Amount": -10}], "Parties": par})).issues)
    ck("bad date quarantined", lambda: load_excel(mk({"Bills": [{"Date": "31/31/2026", "Ref. No.": "X1", "Party's Name": "A", "Delivery Date": "2026-10-02", "Bill Amount": 10}], "Parties": par})).issues)
    ck("orphan receipt reported", lambda: any("not in Bills" in i.problem for i in load_excel(mk({"Bills": [{"Date": "2026-10-01", "Ref. No.": "X1", "Party's Name": "A", "Delivery Date": "2026-10-02", "Bill Amount": 10}], "Parties": par, "Receipts": [{"Date": "2026-10-05", "Against Ref.": "NOPE", "Amount": 5}]})).issues))

    def offline_llm():
        os.environ["DUESPILOT_OFFLINE"] = "1"
        C.OFFLINE = True
        try:
            from pydantic import BaseModel

            from duespilot.llm import LLMUnavailable, structured

            class M(BaseModel):
                x: int
            try:
                structured("s", "u", M, "probe")
                return False
            except LLMUnavailable:
                return True
        finally:
            os.environ["DUESPILOT_OFFLINE"] = "0"
            C.OFFLINE = False
    ck("AI unavailable -> LLMUnavailable raised (callers use safe templates)", offline_llm)

    def pinecone_down():
        from duespilot.law.search import search_law
        hits, found = search_law("compound interest monthly rests bank rate", allow_remote=False)
        return found and hits[0].source == "bm25"
    ck("Pinecone down -> local BM25 search still answers", pinecone_down)

    def budget_guard():
        from duespilot import llm
        old = C.BUDGET_STOP_USD
        C.BUDGET_STOP_USD = 0.0
        try:
            from pydantic import BaseModel

            class M(BaseModel):
                x: int
            try:
                llm.structured("s", "u", M, "probe", models=[C.PRIMARY_MODEL], use_cache=False)
                return False
            except llm.LLMUnavailable as e:
                return "budget" in str(e)
        finally:
            C.BUDGET_STOP_USD = old
    ck("budget reached -> paid model refused", budget_guard)
    passed = sum(c["ok"] for c in checks)
    return {"name": "Robustness & error handling", "passed": passed, "total": len(checks), "score": passed / len(checks), "target": 1.0, "detail": checks}


# ---------------- AI suite: drafts ----------------
# Judge v2. v1 (gpt-5-nano, facts only) wrongly failed correct drafts: it believed MSMED s.16 is "simple interest"
# (the Act says compound interest with monthly rests), punished the by-design rounding to whole rupees, and expected
# interest in step-1 reminders. A judge must see the same ground truth the writer saw: law text, step rules, display rules.
JUDGE_SYSTEM = """You are a strict reviewer of debt-collection messages written for a small Indian manufacturer.
Judge ONLY against the FACTS, the STEP RULES and the LAW TEXT given (they are the ground truth; do not rely on memory of the law).
Display rules (correct, do not penalise): rupee amounts are shown rounded to the nearest whole rupee in Indian grouping
(e.g. ₹14,55,540); a step-1 friendly reminder must NOT mention interest; a waiver offer appears only when WAIVER says it is offered.
Score honestly; most good drafts should pass.
Return JSON with: amounts_consistent (bool: every rupee figure matches FACTS), legally_accurate (bool: no legal claim beyond the
ALLOWED CITATIONS / step; nothing false about the MSMED Act), tone_score (1-5: right tone for the step, polite, no threats),
clarity_score (1-5: clear ask, professional Indian business English), sendable (bool: owner could send with at most trivial edits),
issues (list of short strings)."""


def suite_drafts(limit: int) -> dict:
    from pydantic import BaseModel

    from duespilot import store
    from duespilot.agent import graph as G
    from duespilot.agent.planner import plan_cycle
    from duespilot.agent.templates import REQUIRED_CITES
    from duespilot.ladder import STEP_LABEL, Step
    from duespilot.llm import LLMUnavailable, structured

    class Verdict(BaseModel):
        amounts_consistent: bool
        legally_accurate: bool
        tone_score: int
        clarity_score: int
        sendable: bool
        issues: list[str] = []

    scenarios = []
    for as_of in (date(2026, 12, 28), date(2027, 1, 18)):
        store.reset_demo()
        _, cases = plan_cycle(as_of)
        for c in cases:
            if c["decision"]["is_hold"]:
                continue
            for st in c["decision"]["allowed"]:
                for waiver in ((True, False) if st in (2, 3) else (False,)):
                    scenarios.append((c, int(st), waiver))
    scenarios = scenarios[:limit]
    rows = []
    for c, st, waiver in scenarios:
        state = {"case_id": "eval", "cycle_id": "eval", "facts": c["facts"], "decision": c["decision"], "profile": c["profile"], "trace": [],
                 "strategy": {"step": st, "tone": "warm" if st == 1 else "firm" if st >= 4 else "neutral", "offer_interest_waiver": waiver}}
        state.update(G.law_lookup(state))
        attempts, passed_first = 0, None
        for _ in range(2):
            w = G.writer(state)
            state.update(w)
            k = G.critic_node(state)
            state.update(k)
            attempts += 1
            if passed_first is None:
                passed_first = k["critic"]["passed"]
            if k["critic"]["passed"] or w.get("used_template"):
                break
        final_ok = state["critic"]["passed"]
        verdict = None
        if not state.get("used_template"):
            from duespilot.agent.prompts import STEP_INSTRUCTIONS
            from duespilot.agent.templates import waiver_deadline
            from duespilot.money import inr

            cites = REQUIRED_CITES.get(Step(st), [])
            law_txt = "\n".join(f"[{x['cite']}] {x['text'][:700]}" for x in state.get("law", []) if x["cite"] in cites) or "none (no legal claims allowed)"
            f = c["facts"]
            facts = (f"STEP {st} = {STEP_LABEL[Step(st)]}\nSTEP RULES: {STEP_INSTRUCTIONS[st]}\n"
                     f"WAIVER: {('offered: if the outstanding principal is paid by ' + waiver_deadline(date.fromisoformat(f['as_of'])).strftime('%d %b %Y') + ', the statutory interest is waived') if (waiver and float(f['principal_overdue']) > 0) else 'not offered in this message (correct to omit)'}\n"
                     f"COVERED BY MSMED ACT: {'yes' if (f['covered_unpaid'] or f['interest_only']) else 'no'}\n"
                     f"TOTAL OUTSTANDING {inr(f['principal_overdue'])}; STATUTORY INTEREST {inr(f['interest_due'])}; TOTAL CLAIM {inr(f['total_claim'])}\n"
                     + "\n".join(f"{i['invoice_no']}: outstanding {inr(i['outstanding'])}, interest {inr(i['interest'])}, status {i['status']}, "
                                 f"due {i['due_date']}, covered {i['covered']}" for i in f["chase"])
                     + f"\nLAW TEXT:\n{law_txt}")
            try:
                verdict, _ = structured(JUDGE_SYSTEM, f"FACTS:\n{facts}\n\nDRAFT SUBJECT: {state['draft']['subject']}\nDRAFT BODY:\n{state['draft']['body']}",
                                        Verdict, purpose="judge", models=[C.JUDGE_MODEL], max_tokens=2500)
            except LLMUnavailable:
                verdict = None
        judge_ok = bool(verdict and verdict.amounts_consistent and verdict.legally_accurate and verdict.tone_score >= 4 and verdict.sendable)
        rows.append({"buyer": c["facts"]["buyer"]["name"], "as_of": c["facts"]["as_of"], "step": st, "waiver": waiver,
                     "critic_first_try": passed_first, "critic_final": final_ok, "attempts": attempts,
                     "used_template": bool(state.get("used_template")), "by": state["draft"]["by"],
                     "judge": verdict.model_dump() if verdict else None, "judge_ok": judge_ok,
                     "ok": final_ok and (judge_ok or state.get("used_template")), "words": len(state["draft"]["body"].split())})
    n = len(rows)
    ai = [r for r in rows if not r["used_template"]]
    return {"name": "Message drafts (AI writer → code critic → independent AI judge)", "passed": sum(r["ok"] for r in rows), "total": n,
            "score": sum(r["ok"] for r in rows) / n if n else 0, "target": 0.95,
            "critic_first_try": sum(bool(r["critic_first_try"]) for r in rows) / n if n else 0,
            "critic_final": sum(r["critic_final"] for r in rows) / n if n else 0,
            "judge_pass_ai_drafts": sum(r["judge_ok"] for r in ai) / len(ai) if ai else 0,
            "template_fallbacks": n - len(ai), "detail": rows}


def write_report(results: list[dict], meta: dict) -> None:
    lines = ["# DuesPilot: evaluation report", "", f"*Generated {meta['generated']} · {meta['runtime_s']}s · AI spend so far ${meta['spend_usd']:.4f}*", "",
             "All datasets are synthetic, labelled, and stored in `evals/datasets/`. Re-run: `uv run python -m evals.run_evals`.", "",
             "## How to read this", "",
             "- **Eligibility, interest, ladder** are graded against labels that do **not** come from the production code: an independently "
             "written oracle (different algorithm), hand calculations, and a hand-labelled policy table.",
             "- **Law retrieval** thresholds were tuned on `rag.json`, so the **held-out** set (`rag_holdout.json`, 16 new questions, never "
             "used for tuning) is the honest out-of-sample number. Its misses are kept as-is and listed below.",
             "- **Message drafts**: each AI draft must pass the code critic **and** an independent judge from a different model family "
             "(Claude Haiku 5.5 judging DeepSeek). Judge v1 (GPT-5 nano, numbers only) wrongly failed correct drafts (it believed s.16 is "
             "simple interest); v2 sees the same law text and step rules as the writer. Run 1 with judge v1 is kept in "
             "`evals/results/run1_judge_v1.json` (37.5%).",
             "", "| Suite | Result | Target | Status |", "|---|---|---|---|"]
    for r in results:
        st = "✅" if r["score"] >= r["target"] else "❌"
        lines.append(f"| {r['name']} | **{r['passed']}/{r['total']} ({r['score']:.0%})** | {r['target']:.0%} | {st} |")
    for r in results:
        lines += ["", f"## {r['name']}", ""]
        extra = {k: v for k, v in r.items() if k not in ("name", "passed", "total", "score", "target", "detail")}
        for k, v in extra.items():
            lines.append(f"- **{k.replace('_', ' ')}**: {v:.0%}" if isinstance(v, float) else f"- **{k.replace('_', ' ')}**: {v}")
        det = r["detail"]
        fails = [x for x in (det["random"] + det["golden"] if isinstance(det, dict) else det) if not x.get("ok")]
        lines.append(f"- Failures: {len(fails)}" + ("" if not fails else ""))
        for f in fails[:12]:
            lines.append(f"  - `{json.dumps(f, default=str)[:300]}`")
    (C.ROOT / "docs" / "EVALS.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-ai", action="store_true")
    ap.add_argument("--drafts", type=int, default=40)
    ap.add_argument("--only-drafts", action="store_true", help="re-run just the AI drafts suite and merge into latest.json")
    args = ap.parse_args()
    t0 = time.time()
    if args.only_drafts:
        prev = json.loads((RES / "latest.json").read_text())["results"]
        results = [r for r in prev if not r["name"].startswith("Message drafts")] + [suite_drafts(args.drafts)]
        from duespilot.llm import total_spend

        meta = {"generated": time.strftime("%Y-%m-%d %H:%M"), "runtime_s": round(time.time() - t0), "spend_usd": total_spend()}
        (RES / "latest.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1, default=str))
        write_report(results, meta)
        for r in results:
            print(f"{'PASS' if r['score'] >= r['target'] else 'FAIL'}  {r['score']:6.1%}  {r['passed']:>3}/{r['total']:<3} {r['name']}")
        return
    results = [suite_rules(), suite_interest(), suite_ladder(), suite_rag(allow_remote=not C.OFFLINE), suite_rag(allow_remote=False),
               suite_rag(allow_remote=not C.OFFLINE, file="rag_holdout.json", label=" HELD-OUT, never tuned on"), suite_robustness()]
    if not args.skip_ai and not C.OFFLINE:
        results.append(suite_drafts(args.drafts))
    from duespilot.llm import total_spend

    meta = {"generated": time.strftime("%Y-%m-%d %H:%M"), "runtime_s": round(time.time() - t0), "spend_usd": total_spend()}
    (RES / "latest.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1, default=str))
    write_report(results, meta)
    for r in results:
        print(f"{'PASS' if r['score'] >= r['target'] else 'FAIL'}  {r['score']:6.1%}  {r['passed']:>3}/{r['total']:<3} {r['name']}")
    print(f"spend so far ${meta['spend_usd']:.4f}")


if __name__ == "__main__":
    main()
