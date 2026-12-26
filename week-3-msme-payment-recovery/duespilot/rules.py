"""Eligibility engine: does the MSMED Act protect this invoice, and from which date?

Pure functions, no AI. Every decision returns a reason code plus a plain-English sentence,
so the owner (and the evals) can see exactly why.

Legal basis (MSMED Act 2006 unless stated):
- s.2(n)  "supplier" = a micro or small enterprise (medium enterprises are not covered).
- OM 2 Jul 2021: retail/wholesale traders get Udyam registration only for priority-sector lending,
  not the delayed-payment protection.
- Supreme Court (Silpi Industries 2021; Mahakali Foods 2022 line): the supplier must be registered
  before the supply/contract; a later registration does not cover earlier supplies.
- s.2(b)  acceptance: actual acceptance, or deemed acceptance on the delivery date if the buyer
  raises no written objection within 15 days of delivery. If an objection is raised in time and later
  resolved, acceptance is the date the objection was removed.
- s.15    pay by the agreed date (max 45 days from acceptance); with no written agreement, within 15 days.
- s.16    interest runs from the day after that due date.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from duespilot import config as C
from duespilot.models import Activity, BusinessProfile, Invoice


class Status(StrEnum):
    NOT_DUE = "not_due"
    OVERDUE = "overdue"
    DISPUTED = "disputed"
    PAID_ON_TIME = "paid_on_time"
    PAID_LATE = "paid_late"  # principal paid after the due date -> statutory interest still claimable


class Coverage(StrEnum):
    COVERED = "covered"
    MEDIUM = "not_covered_medium"
    TRADER = "not_covered_trader"
    PRE_REGISTRATION = "not_covered_pre_registration"


COVERAGE_TEXT = {
    Coverage.COVERED: "Protected by the MSMED Act: you are a registered {cat} enterprise and this supply came after your Udyam registration.",
    Coverage.MEDIUM: "Not protected: the MSMED Act's late-payment rules cover only micro and small suppliers, not medium enterprises.",
    Coverage.TRADER: "Not protected: retail/wholesale traders are registered only for priority-sector lending, not for the late-payment rules.",
    Coverage.PRE_REGISTRATION: "Not protected: this supply ({supply}) happened before your Udyam registration ({reg}). Registration does not apply backwards.",
}


@dataclass
class Assessment:
    invoice_no: str
    buyer_id: str
    as_of: date
    coverage: Coverage
    coverage_reason: str
    status: Status
    acceptance_date: date | None
    acceptance_basis: str
    credit_days_applied: int | None
    due_date: date | None
    interest_from: date | None
    billed_net: Decimal
    paid_total: Decimal
    outstanding: Decimal
    days_overdue: int
    flags: list[str] = field(default_factory=list)

    @property
    def covered(self) -> bool:
        return self.coverage == Coverage.COVERED

    @property
    def chaseable(self) -> bool:
        """Something to follow up on: unpaid and overdue, or paid late with interest due (if covered)."""
        return self.status == Status.OVERDUE or (self.status == Status.PAID_LATE and self.covered)


def coverage_of(profile: BusinessProfile, inv: Invoice) -> tuple[Coverage, str]:
    if profile.category.value not in C.COVERED_CATEGORIES:
        return Coverage.MEDIUM, COVERAGE_TEXT[Coverage.MEDIUM]
    if profile.activity == Activity.trading:
        return Coverage.TRADER, COVERAGE_TEXT[Coverage.TRADER]
    supply = min(inv.invoice_date, inv.delivery_date)
    if supply < profile.udyam_registered_on:
        return Coverage.PRE_REGISTRATION, COVERAGE_TEXT[Coverage.PRE_REGISTRATION].format(
            supply=supply.strftime("%d %b %Y"), reg=profile.udyam_registered_on.strftime("%d %b %Y")
        )
    return Coverage.COVERED, COVERAGE_TEXT[Coverage.COVERED].format(cat=profile.category.value)


def acceptance_of(inv: Invoice) -> tuple[date | None, str]:
    """Return (acceptance date, basis). None means an open, in-time dispute (not yet accepted)."""
    window_end = inv.delivery_date + timedelta(days=C.OBJECTION_WINDOW_DAYS)
    objection_in_time = inv.objection_raised_on is not None and inv.objection_raised_on <= window_end
    if objection_in_time:
        if inv.objection_resolved_on:
            return inv.objection_resolved_on, (
                f"Buyer objected in writing on {inv.objection_raised_on:%d %b %Y} (within 15 days); "
                f"objection removed on {inv.objection_resolved_on:%d %b %Y}, so that is the acceptance date."
            )
        return None, f"Buyer objected in writing on {inv.objection_raised_on:%d %b %Y} (within 15 days of delivery) and it is still open."
    basis = f"No written objection within 15 days of delivery, so deemed accepted on the delivery date ({inv.delivery_date:%d %b %Y})."
    if inv.objection_raised_on:
        basis += f" (The objection on {inv.objection_raised_on:%d %b %Y} came after the 15-day window.)"
    return inv.delivery_date, basis


def assess(profile: BusinessProfile, inv: Invoice, as_of: date | None = None) -> Assessment:
    as_of = as_of or C.today()
    coverage, cov_reason = coverage_of(profile, inv)
    payments = [p for p in inv.payments if p.paid_on <= as_of]
    paid = sum((p.amount for p in payments), Decimal("0"))
    billed = inv.billed_net
    outstanding = max(billed - paid, Decimal("0"))
    flags: list[str] = []
    if paid > billed:
        flags.append("overpaid")

    acc, basis = acceptance_of(inv)
    if acc is None:
        return Assessment(inv.invoice_no, inv.buyer_id, as_of, coverage, cov_reason, Status.DISPUTED, None, basis,
                          None, None, None, billed, paid, outstanding, 0, flags + ["open_dispute"])

    if inv.written_agreement and inv.agreed_credit_days is not None:
        days = inv.agreed_credit_days
        if days > C.MAX_CREDIT_DAYS and coverage == Coverage.COVERED:
            flags.append("terms_capped_45")
            days = C.MAX_CREDIT_DAYS
    else:
        days = C.DEFAULT_CREDIT_DAYS if coverage == Coverage.COVERED else (inv.agreed_credit_days or C.DEFAULT_CREDIT_DAYS)
        if coverage == Coverage.COVERED:
            flags.append("no_written_agreement_15_days")
    due = acc + timedelta(days=days)
    interest_from = due + timedelta(days=1)

    if outstanding == 0:
        last_pay = max((p.paid_on for p in payments), default=None)
        status = Status.PAID_LATE if last_pay and last_pay > due else Status.PAID_ON_TIME
        overdue_days = (last_pay - due).days if status == Status.PAID_LATE else 0
    elif as_of > due:
        status, overdue_days = Status.OVERDUE, (as_of - due).days
    else:
        status, overdue_days = Status.NOT_DUE, 0

    if status == Status.OVERDUE and (as_of - due).days > C.LIMITATION_YEARS * 365:
        flags.append("possibly_time_barred")
    if 0 < paid < billed:
        flags.append("part_paid")

    return Assessment(inv.invoice_no, inv.buyer_id, as_of, coverage, cov_reason, status, acc, basis, days, due,
                      interest_from, billed, paid, outstanding, overdue_days, flags)
