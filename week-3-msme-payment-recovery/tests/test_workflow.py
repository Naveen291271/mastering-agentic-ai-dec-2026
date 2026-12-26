"""End-to-end workflow: approve → routed queue → mailbox delivery → advocate → reply → payment → dashboard numbers."""
import email
from decimal import Decimal
from email import policy

from duespilot import config as C
from duespilot import workflow
from duespilot.agent import graph as G
from duespilot.agent.planner import plan_cycle
from duespilot.delivery import resolve
from duespilot.rules import Status, assess


def _case(cases, bid):
    return next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == bid)


def test_reminder_is_delivered_to_local_mailbox_as_email_with_pdf(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B02")
    G.start_case(c)
    out = G.resume_case(c["case_id"], {"action": "approve"})
    assert out["result"]["queue"] == "sent"
    m = demo.message(out["result"]["message_id"])
    eml, pdf = resolve(m["meta"]["delivered"]["eml"]), resolve(m["meta"]["delivered"]["pdf"])
    assert eml.exists() and pdf.exists() and pdf.read_bytes()[:4] == b"%PDF"
    em = email.message_from_bytes(eml.read_bytes(), policy=policy.default)
    assert em["To"] == c["facts"]["buyer"]["email"] and "₹17,05,100" in em.get_body(preferencelist=("plain",)).get_content()
    assert [a.get_filename() for a in em.iter_attachments()] == [pdf.name]


def test_legal_notice_goes_to_advocate_then_delivered(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B01")
    G.start_case(c)
    out = G.resume_case(c["case_id"], {"action": "approve"})
    assert out["result"]["queue"] == "with_advocate"
    mid = out["result"]["message_id"]
    assert not demo.message(mid)["meta"].get("delivered")  # not delivered until the advocate approves
    workflow.advocate_approve(mid, "Adv. Test")
    m = demo.message(mid)
    assert m["status"] == "sent" and not m["body"].upper().startswith("DRAFT") and resolve(m["meta"]["delivered"]["eml"]).exists()


def test_advocate_can_return(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B01")
    G.start_case(c)
    mid = G.resume_case(c["case_id"], {"action": "approve"})["result"]["message_id"]
    workflow.advocate_return(mid, "Adv. Test", "Add PO numbers")
    assert demo.message(mid)["status"] == "returned"
    assert demo.last_step("B01")[0] == 3  # a returned notice does not count as sent


def test_odr_ready_to_file_then_filed(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B11")
    G.start_case(c)
    out = G.resume_case(c["case_id"], {"action": "approve"})
    assert out["result"]["queue"] == "ready_to_file"
    workflow.mark_filed(out["result"]["message_id"], "ODR/TN/2026/000123")
    assert demo.message(out["result"]["message_id"])["status"] == "filed"


def test_paid_reply_records_payments_and_clears_overdue(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B02")
    G.start_case(c)
    mid = G.resume_case(c["case_id"], {"action": "approve"})["result"]["message_id"]
    r = workflow.log_outcome(mid, "paid")
    assert r["fully_paid"] and len(r["applied"]) == 2
    prof = demo.get_profile()
    assert not [i for i in demo.invoices("B02") if assess(prof, i, C.today()).status == Status.OVERDUE]
    assert demo.message(mid)["status"] == "closed"


def test_part_payment_goes_to_oldest_invoice_first_and_promise_holds(demo):
    _, cases = plan_cycle()
    c = _case(cases, "B06")
    G.start_case(c)
    mid = G.resume_case(c["case_id"], {"action": "approve"})["result"]["message_id"]
    r = workflow.log_outcome(mid, "paid", amount=Decimal("100000"))
    assert not r["fully_paid"] and r["applied"][0][0] == "SLP/26-27/0419"  # oldest due first
    from datetime import date

    workflow.log_outcome(mid, "promised", promise_date=date(2027, 1, 15))
    assert demo.message(mid)["status"] == "promised" and demo.latest_promise("B06") == date(2027, 1, 15)
    _, cases2 = plan_cycle()
    assert _case(cases2, "B06")["decision"]["recommended"] in ("hold_promise", "hold_recent_contact")


def test_counsel_signed_notice_drops_draft_banner_below_reference(demo):
    """The advocate desk puts 'Ref. No.' above the notice; the DRAFT banner must still be removed on signing."""
    from datetime import date

    mid = demo.add_message("B01", 4, date(2026, 12, 24), "with_advocate", "email", "case-x", "a@b.in", "DRAFT - Legal notice",
                           "DRAFT - review with your advocate or CA before sending.\nDate: 24 December 2026\nTo,\nKaveri", {})
    workflow.advocate_approve(mid, "Adv. R. Srinivasan", "Legal notice",
                              "Ref. No.: LN/SLP/2026/101\n\n" + demo.message(mid)["body"] + "\n\nIssued through counsel:\nAdv. R. Srinivasan")
    m = demo.message(mid)
    assert m["status"] == "sent" and "DRAFT" not in m["body"] and m["body"].startswith("Ref. No.")
