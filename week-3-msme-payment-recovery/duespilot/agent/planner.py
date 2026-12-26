"""Cycle planner (deterministic): ledger -> per-buyer facts -> ladder decision -> one case per buyer.

This is the "weekly cycle" the owner starts on Monday. No AI here: the facts must be exact.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from decimal import Decimal

from duespilot import config as C
from duespilot import store
from duespilot.interest import interest_for_invoice
from duespilot.ladder import HOLD_LABEL, STEP_LABEL, BuyerSituation, Decision, Hold, Step, decide
from duespilot.models import BusinessProfile, Buyer, Invoice, Relationship
from duespilot.money import inr, rnd
from duespilot.rules import Assessment, Status, assess


def invoice_fact(inv: Invoice, a: Assessment, as_of: date) -> dict:
    r = interest_for_invoice(inv, a.interest_from, as_of) if (a.covered and a.chaseable) else None
    return {
        "invoice_no": inv.invoice_no, "invoice_date": inv.invoice_date.isoformat(), "delivery_date": inv.delivery_date.isoformat(),
        "amount": str(rnd(inv.amount)), "credit_note": str(rnd(inv.credit_note_amount)), "paid": str(rnd(a.paid_total)),
        "outstanding": str(rnd(a.outstanding)), "status": a.status.value, "covered": a.covered,
        "coverage": a.coverage.value, "coverage_reason": a.coverage_reason,
        "acceptance_date": a.acceptance_date.isoformat() if a.acceptance_date else None, "acceptance_basis": a.acceptance_basis,
        "credit_days": a.credit_days_applied, "due_date": a.due_date.isoformat() if a.due_date else None,
        "days_overdue": a.days_overdue, "flags": a.flags,
        "interest": str(r.interest) if r else "0.00",
        "last_paid_on": max((p.paid_on for p in inv.payments if p.paid_on <= as_of), default=None).isoformat()
        if any(p.paid_on <= as_of for p in inv.payments) else None,
        "interest_periods": [
            {"from": p.start.isoformat(), "to": p.end.isoformat(), "days": p.days, "base": str(p.base),
             "rate_pct": str(p.annual_rate_pct), "interest": str(p.interest)} for p in (r.periods if r else [])],
        "interest_note": r.note if r else "",
        "po_number": inv.po_number, "description": inv.description, "objection_note": inv.objection_note,
    }


def buyer_facts(profile: BusinessProfile, b: Buyer, invs: list[Invoice], as_of: date) -> dict:
    rows = []
    for inv in invs:
        a = assess(profile, inv, as_of)
        rows.append((inv, a))
    chase = [invoice_fact(i, a, as_of) for i, a in rows if a.chaseable]
    disputed = [invoice_fact(i, a, as_of) for i, a in rows if a.status == Status.DISPUTED]
    not_due = [invoice_fact(i, a, as_of) for i, a in rows if a.status == Status.NOT_DUE]
    covered_unpaid = [f for f in chase if f["covered"] and f["status"] == "overdue"]
    uncovered_unpaid = [f for f in chase if not f["covered"] and f["status"] == "overdue"]
    interest_only = [f for f in chase if f["covered"] and f["status"] == "paid_late"]
    principal = sum((Decimal(f["outstanding"]) for f in chase), Decimal("0"))
    interest = sum((Decimal(f["interest"]) for f in chase), Decimal("0"))
    last, last_on = store.last_step(b.buyer_id, before=as_of)
    promise = store.latest_promise(b.buyer_id)
    paid_since_promise = None
    if promise:
        paid_since_promise = all(Decimal(f["outstanding"]) == 0 for f in chase if f["status"] == "overdue") and bool(chase)
    return {
        "buyer": b.model_dump(mode="json"), "as_of": as_of.isoformat(),
        "chase": chase, "disputed": disputed, "not_due": not_due,
        "covered_unpaid": bool(covered_unpaid), "uncovered_unpaid": bool(uncovered_unpaid), "interest_only": bool(interest_only) and not covered_unpaid,
        "principal_overdue": str(rnd(principal)), "interest_due": str(rnd(interest)), "total_claim": str(rnd(principal + interest)),
        "max_days_overdue": max((f["days_overdue"] for f in chase), default=0),
        "last_step": last, "last_step_on": last_on.isoformat() if last_on else None,
        "promise_date": promise.isoformat() if promise else None, "promise_kept": paid_since_promise,
        "override_strategic": store.override_strategic(b.buyer_id),
        "time_barred_risk": any("possibly_time_barred" in f["flags"] for f in chase),
    }


def situation(f: dict) -> BuyerSituation:
    b = f["buyer"]
    return BuyerSituation(
        buyer_id=b["buyer_id"], as_of=date.fromisoformat(f["as_of"]), max_days_overdue=f["max_days_overdue"],
        covered_unpaid=f["covered_unpaid"], uncovered_unpaid=f["uncovered_unpaid"], interest_only=f["interest_only"],
        has_open_dispute=bool(f["disputed"]), strategic=b["relationship"] == Relationship.strategic.value,
        is_company=b["is_company"], last_step=Step(f["last_step"]),
        last_step_on=date.fromisoformat(f["last_step_on"]) if f["last_step_on"] else None,
        promise_date=date.fromisoformat(f["promise_date"]) if f["promise_date"] else None,
        promise_kept=f["promise_kept"], owner_override_strategic=f["override_strategic"])


def decision_dict(d: Decision) -> dict:
    def lab(x):
        return STEP_LABEL[x] if isinstance(x, Step) else HOLD_LABEL[x]

    def val(x):
        return int(x) if isinstance(x, Step) else x.value

    return {"recommended": val(d.recommended), "recommended_label": lab(d.recommended), "is_hold": d.is_hold,
            "allowed": [val(x) for x in d.allowed], "allowed_labels": [lab(x) for x in d.allowed],
            "reasons": d.reasons, "caps": d.caps}


def plan_cycle(as_of: date | None = None) -> tuple[str, list[dict]]:
    """Create this week's cycle. Returns (cycle_id, case payloads). Actionable cases still need the agent."""
    as_of = as_of or C.today()
    profile = store.get_profile()
    if profile is None:
        raise RuntimeError("Set up your business profile first.")
    out = []
    by_buyer: dict[str, list[Invoice]] = {}
    for inv in store.invoices():
        by_buyer.setdefault(inv.buyer_id, []).append(inv)
    for b in store.buyers():
        f = buyer_facts(profile, b, by_buyer.get(b.buyer_id, []), as_of)
        d = decide(situation(f))
        if d.is_hold and d.recommended == Hold.NOTHING_DUE:
            continue
        out.append({"facts": f, "decision": decision_dict(d), "profile": profile.model_dump(mode="json")})
    stats = {"buyers_with_dues": len(out),
             "actionable": sum(1 for c in out if not c["decision"]["is_hold"]),
             "on_hold": sum(1 for c in out if c["decision"]["is_hold"]),
             "principal_overdue": str(sum(Decimal(c["facts"]["principal_overdue"]) for c in out)),
             "interest_due": str(sum(Decimal(c["facts"]["interest_due"]) for c in out))}
    cycle_id = store.new_cycle(as_of, stats)
    for c in out:
        case_id = f"{cycle_id}-{c['facts']['buyer']['buyer_id']}"
        c["case_id"], c["cycle_id"] = case_id, cycle_id
        status = "hold" if c["decision"]["is_hold"] else "queued"
        store.upsert_case(case_id, cycle_id, c["facts"]["buyer"]["buyer_id"], status, None, c)
    store.audit("system", "plan_cycle", detail=f"{cycle_id}: {stats}")
    return cycle_id, out


def summary_line(f: dict) -> str:
    return (f"{f['buyer']['name']}: {inr(f['principal_overdue'])} overdue + {inr(f['interest_due'])} statutory interest, "
            f"oldest {f['max_days_overdue']} days past due")


__all__ = ["plan_cycle", "buyer_facts", "situation", "decision_dict", "summary_line", "asdict"]
