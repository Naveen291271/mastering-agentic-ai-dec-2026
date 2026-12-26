"""Workflow routing: what happens to a message after the owner approves it, and every later click.

  Owner approves ──► step 1-3 (reminders, tax note) ──► DELIVERED to local mailbox ──► "Sent · awaiting reply"
                 ├─► step 4 (legal notice)          ──► "With advocate" ──► advocate approves ──► DELIVERED ──► "Sent"
                 │                                                     └─► advocate returns ──► back to owner (next cycle)
                 └─► step 5 (ODR pack)              ──► "ODR · ready to file" ──► owner files, enters ref ──► "ODR · filed"

  "Sent" ──► log reply: Paid ──► payment recorded on the invoices ──► "Paid · closed" (dashboard updates)
                        Promised (date) ──► "Promised to pay" (next cycle holds until that date)
                        Disputed ──► "Disputed" (never chased)
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from duespilot import config as C
from duespilot import store
from duespilot.delivery import deliver
from duespilot.rules import Status, assess


def route_approved(mid: str, step: int, profile: dict, buyer: dict, on: date, odr_pack: str | None = None) -> str:
    """Called by the agent's outbox node right after the owner approves. Returns the queue (status) it went to."""
    m = store.message(mid)
    if step in (1, 2, 3):
        d = deliver(m, buyer, profile, on)
        store.update_message(mid, "sent", delivered=d, delivered_on=on.isoformat())
        store.audit("system", f"delivered_step_{step}", m["case_id"], buyer["buyer_id"], d["eml"])
        return "sent"
    if step == 4:
        store.update_message(mid, "with_advocate", routed_on=on.isoformat())
        store.audit("system", "routed_to_advocate", m["case_id"], buyer["buyer_id"])
        return "with_advocate"
    store.update_message(mid, "ready_to_file", odr_pack=odr_pack, routed_on=on.isoformat())
    store.audit("system", "odr_ready_to_file", m["case_id"], buyer["buyer_id"], odr_pack or "")
    return "ready_to_file"


def advocate_approve(mid: str, reviewer: str, subject: str | None = None, body: str | None = None, on: date | None = None) -> dict:
    """The advocate/CA approves the legal notice (optionally edited); it is then delivered."""
    on = on or C.today()
    m = store.message(mid)
    if m["status"] != "with_advocate":
        raise ValueError(f"message is '{m['status']}', not with the advocate")
    new_body = body if body is not None else m["body"]
    # the advocate's approval removes the draft banner wherever it sits (e.g. below a reference line)
    new_body = re.sub(r"(?m)^[ \t]*DRAFT[ \t]*[-–:][^\n]*\n?", "", new_body, count=1)
    if new_body.lstrip().startswith("DRAFT"):  # the banner is upper-case; "Draft schedule..." is ordinary text
        new_body = new_body.lstrip().split("\n", 1)[1].lstrip() if "\n" in new_body.lstrip() else new_body
    new_subject = (subject or m["subject"]).replace("DRAFT - ", "")
    with store.conn() as c:
        c.execute("UPDATE messages SET subject=?, body=? WHERE id=?", (new_subject, new_body, mid))
    m = store.message(mid)
    buyer = store.buyer(m["buyer_id"]).model_dump(mode="json")
    profile = store.get_profile().model_dump(mode="json")
    d = deliver(m, buyer, profile, on)
    store.update_message(mid, "sent", delivered=d, delivered_on=on.isoformat(), advocate=reviewer)
    store.audit(reviewer, "advocate_approved_and_sent", m["case_id"], m["buyer_id"], d["eml"])
    return d


def advocate_return(mid: str, reviewer: str, note: str) -> None:
    store.update_message(mid, "returned", advocate=reviewer, advocate_note=note)
    store.audit(reviewer, "advocate_returned", store.message(mid)["case_id"], store.message(mid)["buyer_id"], note)


def mark_filed(mid: str, reference: str, on: date | None = None) -> None:
    on = on or C.today()
    store.update_message(mid, "filed", odr_reference=reference, filed_on=on.isoformat())
    m = store.message(mid)
    store.audit("owner", "odr_filed", m["case_id"], m["buyer_id"], reference)


def overdue_invoices(buyer_id: str, on: date) -> list[tuple]:
    prof = store.get_profile()
    rows = []
    for inv in store.invoices(buyer_id):
        a = assess(prof, inv, on)
        if a.status == Status.OVERDUE:
            rows.append((inv, a))
    return sorted(rows, key=lambda r: r[1].due_date)


def log_outcome(mid: str, kind: str, on: date | None = None, amount: Decimal | None = None, promise_date: date | None = None,
                note: str = "") -> dict:
    """Owner logs what the buyer did after a message. Moves the message to the next queue and updates memory."""
    on = on or C.today()
    m = store.message(mid)
    bid = m["buyer_id"]
    result: dict = {"kind": kind}
    if kind == "paid":
        rows = overdue_invoices(bid, on)
        due_total = sum((a.outstanding for _, a in rows), Decimal("0"))
        amt = Decimal(str(amount)) if amount is not None else due_total
        left = amt
        applied = []
        for inv, a in rows:  # oldest invoice first
            if left <= 0:
                break
            pay = min(left, a.outstanding)
            store.add_payment(inv.invoice_no, on, pay, reference=f"logged via DuesPilot ({m['id'][:6]})")
            applied.append((inv.invoice_no, str(pay)))
            left -= pay
        fully = amt >= due_total
        # a part payment must not cancel an earlier promise in memory, so it gets its own kind
        store.add_reply(bid, on, "paid" if fully else "part_paid", note or f"{'Paid' if fully else 'Part payment'} ₹{amt}", None)
        store.update_message(mid, "closed" if fully else m["status"], outcome="paid" if fully else "part_paid",
                             paid_amount=str(amt), applied=applied, outcome_on=on.isoformat())
        result.update(applied=applied, fully_paid=fully, amount=str(amt))
    elif kind == "promised":
        store.add_reply(bid, on, "promise", note or "Promised to pay", promise_date)
        store.update_message(mid, "promised", outcome="promised", promise_date=promise_date.isoformat() if promise_date else None,
                             outcome_on=on.isoformat())
    elif kind == "disputed":
        store.add_reply(bid, on, "dispute", note or "Buyer disputes", None)
        store.update_message(mid, "disputed", outcome="disputed", outcome_on=on.isoformat())
    else:  # no reply / other note: stays in the same queue
        store.add_reply(bid, on, "note", note or "No reply yet", None)
        store.update_message(mid, None, last_note=note or "No reply yet", outcome_on=on.isoformat())
    return result
