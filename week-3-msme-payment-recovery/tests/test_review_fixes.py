"""Regression tests for findings from the AI expert reviewers (docs/REVIEWS.md #34-#48)."""
import io
from datetime import date

import pandas as pd

from duespilot import config as C
from duespilot.agent import graph as G
from duespilot.agent.planner import plan_cycle
from duespilot.ladder import BuyerSituation, Hold, Step, decide
from duespilot.ledger import load_excel


def test_odr_waits_when_notice_date_unknown():
    s = BuyerSituation(buyer_id="B", as_of=date(2026, 12, 28), max_days_overdue=200, covered_unpaid=True, uncovered_unpaid=False,
                       interest_only=False, has_open_dispute=False, strategic=False, is_company=True,
                       last_step=Step.LEGAL_NOTICE, last_step_on=None)
    assert decide(s).recommended == Hold.NOTICE_PERIOD


def test_owner_edit_that_breaks_the_rules_is_blocked(demo):
    _, cases = plan_cycle()
    c = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B02")
    v = G.start_case(c)
    bad = v["draft"]["body"].replace("₹17,05,100", "₹20,00,000") + "\nWe will file a police complaint."
    out = G.resume_case(c["case_id"], {"action": "edit", "subject": v["draft"]["subject"], "body": bad})
    assert G.is_paused(c["case_id"])  # back at approval, not sent
    assert out["critic"]["after_owner_edit"] and not out["critic"]["passed"]
    assert not [m for m in demo.messages("B02") if m["case_id"]]


def _xlsx(bills, parties, receipts):
    b = io.BytesIO()
    with pd.ExcelWriter(b) as xw:
        pd.DataFrame(bills).to_excel(xw, sheet_name="Bills", index=False)
        pd.DataFrame(parties).to_excel(xw, sheet_name="Parties", index=False)
        pd.DataFrame(receipts, columns=["Date", "Against Ref.", "Amount"]).to_excel(xw, sheet_name="Receipts", index=False)
    b.seek(0)
    return b


def test_buyer_identity_is_stable_and_blank_company_means_company():
    parties = [{"Party's Name": "Acme Foods Pvt Ltd", "Contact Person": "A", "Email": "a@x.example.in", "Company": None},
               {"Party's Name": "Zed & Co", "Contact Person": "Z", "Email": "z@x.example.in", "Company": "N"}]
    bills = [{"Date": "2026-10-01", "Ref. No.": "I1", "Party's Name": "Acme Foods Pvt Ltd", "Delivery Date": "2026-10-02", "Bill Amount": 100}]
    a = load_excel(_xlsx(bills, parties, []))
    b = load_excel(_xlsx(bills, list(reversed(parties)), []))  # re-sorted sheet -> same ids
    ids_a = {x.name: x.buyer_id for x in a.buyers}
    ids_b = {x.name: x.buyer_id for x in b.buyers}
    assert ids_a == ids_b and ids_a["Acme Foods Pvt Ltd"] == "P-ACMEFOODSPVTLTD"
    assert {x.name: x.is_company for x in a.buyers} == {"Acme Foods Pvt Ltd": True, "Zed & Co": False}


def test_receipts_of_rejected_bills_are_still_reported():
    parties = [{"Party's Name": "Acme", "Contact Person": "A", "Email": "a@x.example.in"}]
    bills = [{"Date": "2026-10-01", "Ref. No.": "BAD1", "Party's Name": "Acme", "Delivery Date": "2026-10-02", "Bill Amount": -5}]
    receipts = [{"Date": "2026-10-05", "Against Ref.": "BAD1", "Amount": 5}]
    ld = load_excel(_xlsx(bills, parties, receipts))
    assert any("not in Bills" in i.problem for i in ld.issues)


def test_budget_guard_fails_closed_for_unknown_paid_models():
    from duespilot import llm

    old = C.BUDGET_STOP_USD
    C.BUDGET_STOP_USD = 0.0
    C.OFFLINE = False
    try:
        from pydantic import BaseModel

        class M(BaseModel):
            x: int

        try:
            llm.structured("s", "u", M, "probe", models=["some/unpriced-paid-model"], use_cache=False)
            raise AssertionError("should have been blocked")
        except llm.LLMUnavailable as e:
            assert "budget" in str(e)
    finally:
        C.BUDGET_STOP_USD = old
        C.OFFLINE = True


def test_transient_error_detection_is_precise():
    from duespilot.llm import _is_transient

    assert _is_transient(RuntimeError("Error code: 429 - rate limit"))
    assert not _is_transient(RuntimeError("could not generate an accurate moderate answer"))


def test_round4_signing_keeps_body_lines_that_start_with_draft(demo):
    """Only the DRAFT banner is removed when counsel signs; a body line such as 'Draft schedule attached' stays."""
    from datetime import date

    from duespilot import workflow

    mid = demo.add_message("B01", 4, date(2026, 12, 24), "with_advocate", "email", "case-r4", "a@b.in", "DRAFT - Notice",
                           "DRAFT - review with your advocate or CA before sending.\nDraft schedule of payments is attached.\nTo,\nKaveri", {})
    workflow.advocate_approve(mid, "Adv. R. Srinivasan")
    body = demo.message(mid)["body"]
    assert "review with your advocate" not in body and "Draft schedule of payments is attached." in body


def test_round4_stored_paths_cannot_escape_the_runtime_folder():
    from duespilot.delivery import resolve

    assert resolve("/etc/passwd") is None
    assert resolve("../../etc/passwd") is None
    assert resolve("mailbox/x.eml") is not None


def test_round4_approving_a_failed_edit_goes_back_to_the_owner(demo):
    """An owner edit that fails the checks, then a plain 'approve', must return to approval (not crash at the outbox)."""
    from duespilot.agent.graph import is_paused, resume_case, start_case
    from duespilot.agent.planner import plan_cycle

    _, cases = plan_cycle()
    c = next(x for x in cases if not x["decision"]["is_hold"])
    start_case(c)
    resume_case(c["case_id"], {"action": "edit", "subject": "x", "body": "Please pay ₹1 for invoice ZZZ/00-00/000."})
    out = resume_case(c["case_id"], {"action": "approve"})
    assert not (out.get("result") or {}).get("queue")
    assert is_paused(c["case_id"])
