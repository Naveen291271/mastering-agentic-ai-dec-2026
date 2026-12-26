from datetime import date
from decimal import Decimal

import pytest

from duespilot.models import Activity, BusinessProfile, Category, Invoice, Payment
from duespilot.rules import Coverage, Status, assess

PROF = BusinessProfile(name="X", udyam_number="UDYAM-TN-00-0000001", category=Category.small, activity=Activity.manufacturing,
                       udyam_registered_on=date(2023, 3, 14), city="Chennai", state="TN")
TODAY = date(2026, 12, 28)


def inv(**kw):
    base = dict(invoice_no="I1", buyer_id="B1", invoice_date=date(2026, 10, 1), delivery_date=date(2026, 10, 2), amount=Decimal("100000"))
    base.update(kw)
    return Invoice(**base)


def test_no_agreement_uses_15_days():
    a = assess(PROF, inv(), TODAY)
    assert a.due_date == date(2026, 10, 17) and a.interest_from == date(2026, 10, 18)
    assert a.status == Status.OVERDUE and a.days_overdue == 72
    assert "no_written_agreement_15_days" in a.flags


def test_written_terms_over_45_are_capped():
    a = assess(PROF, inv(written_agreement=True, agreed_credit_days=60), TODAY)
    assert a.credit_days_applied == 45 and "terms_capped_45" in a.flags
    assert a.due_date == date(2026, 11, 16)


def test_objection_within_15_days_resolved_moves_acceptance():
    a = assess(PROF, inv(written_agreement=True, agreed_credit_days=30, objection_raised_on=date(2026, 10, 10),
                         objection_resolved_on=date(2026, 11, 1)), TODAY)
    assert a.acceptance_date == date(2026, 11, 1) and a.due_date == date(2026, 12, 1)


def test_open_objection_within_window_is_dispute():
    a = assess(PROF, inv(objection_raised_on=date(2026, 10, 15)), TODAY)
    assert a.status == Status.DISPUTED and a.acceptance_date is None


def test_late_objection_does_not_delay_acceptance():
    a = assess(PROF, inv(objection_raised_on=date(2026, 10, 30)), TODAY)
    assert a.acceptance_date == date(2026, 10, 2) and a.status == Status.OVERDUE


@pytest.mark.parametrize("cat,act,code", [(Category.medium, Activity.manufacturing, Coverage.MEDIUM),
                                          (Category.micro, Activity.trading, Coverage.TRADER)])
def test_not_covered_categories(cat, act, code):
    p = PROF.model_copy(update={"category": cat, "activity": act})
    assert assess(p, inv(), TODAY).coverage == code


def test_supply_before_registration_not_covered():
    a = assess(PROF, inv(invoice_date=date(2023, 1, 5), delivery_date=date(2023, 1, 6)), TODAY)
    assert a.coverage == Coverage.PRE_REGISTRATION and "possibly_time_barred" in a.flags


def test_paid_late_and_on_time():
    late = assess(PROF, inv(payments=[Payment(paid_on=date(2026, 11, 20), amount=Decimal("100000"))]), TODAY)
    ontime = assess(PROF, inv(payments=[Payment(paid_on=date(2026, 10, 10), amount=Decimal("100000"))]), TODAY)
    assert late.status == Status.PAID_LATE and late.days_overdue == 34
    assert ontime.status == Status.PAID_ON_TIME


def test_part_payment_and_credit_note():
    a = assess(PROF, inv(credit_note_amount=Decimal("5000"), payments=[Payment(paid_on=date(2026, 11, 1), amount=Decimal("45000"))]), TODAY)
    assert a.outstanding == Decimal("50000") and "part_paid" in a.flags


def test_not_due_yet():
    a = assess(PROF, inv(invoice_date=date(2026, 12, 20), delivery_date=date(2026, 12, 21)), TODAY)
    assert a.status == Status.NOT_DUE and a.days_overdue == 0


def test_invalid_invoices_rejected():
    with pytest.raises(ValueError):
        inv(written_agreement=True, agreed_credit_days=None)
    with pytest.raises(ValueError):
        inv(objection_raised_on=date(2026, 9, 1))
