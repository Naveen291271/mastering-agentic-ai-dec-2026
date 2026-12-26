"""Statutory interest under MSMED Act s.16: compound interest with monthly rests at 3 x the RBI Bank Rate.

Plain code, exact Decimal maths, no AI. Every result carries a period-by-period table so the owner can
click "show calculation" and see each month.

How it works (documented assumptions; a CA can change them in one place):
1. Interest starts the day after the due date (s.16 + rules.assess).
2. The year is split into monthly rests from that start date (start + 1 month, + 2 months, ...).
3. Within a rest, interest accrues daily (actual/365) on (unpaid principal + interest capitalised at
   earlier rests). At each rest, the interest earned in that month is added to the base (compounding).
4. Rate for a rest = 3 x the Bank Rate in force on the first day of that rest (config/bank_rate.yaml).
5. Part payments reduce the principal from the payment date (applied to principal first).
6. Once the principal is fully paid, no further interest accrues; the interest already earned stays claimable.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from duespilot import config as C
from duespilot.models import Invoice, Payment
from duespilot.money import D, rnd


@dataclass
class Period:
    start: date
    end: date  # exclusive
    days: int
    base: Decimal  # principal + capitalised interest during this slice
    annual_rate_pct: Decimal
    interest: Decimal


@dataclass
class InterestResult:
    interest: Decimal
    principal_outstanding: Decimal
    total_claim: Decimal
    periods: list[Period] = field(default_factory=list)
    accrual_start: date | None = None
    accrual_end: date | None = None
    note: str = ""


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def bank_rate_on(d: date) -> Decimal:
    rate = None
    for eff, r, _ in C.bank_rates():
        if eff <= d:
            rate = r
    if rate is None:
        raise ValueError(f"No Bank Rate configured on or before {d}")
    return D(rate)


def statutory_interest(
    principal: Decimal,
    interest_from: date,
    as_of: date,
    payments: list[Payment] | None = None,
) -> InterestResult:
    """Interest owed under s.16 on `principal` (net amount billed) from `interest_from` up to and including `as_of`."""
    principal = D(principal)
    pays = sorted((p for p in (payments or []) if p.paid_on <= as_of), key=lambda p: p.paid_on)
    # Payments on or before the start reduce principal before any interest runs.
    unpaid = principal
    later: list[Payment] = []
    for p in pays:
        if p.paid_on < interest_from:
            unpaid -= p.amount
        else:
            later.append(p)
    unpaid = max(unpaid, Decimal("0"))
    end_excl = as_of + timedelta(days=1)
    if unpaid == 0 or interest_from >= end_excl:
        return InterestResult(Decimal("0.00"), unpaid, rnd(unpaid), [], interest_from, as_of,
                              "No interest: nothing was unpaid after the due date." if unpaid == 0 else "Not yet overdue.")

    periods: list[Period] = []
    capitalised = Decimal("0")
    rest_start = interest_from
    k = 0
    pay_i = 0
    while rest_start < end_excl and unpaid > 0:
        k += 1
        rest_end = min(add_months(interest_from, k), end_excl)
        rate = bank_rate_on(rest_start) * C.INTEREST_MULTIPLIER
        month_interest = Decimal("0")
        seg_start = rest_start
        while seg_start < rest_end and unpaid > 0:
            # next payment inside this rest splits the slice
            seg_end = rest_end
            if pay_i < len(later) and later[pay_i].paid_on < rest_end:
                seg_end = max(later[pay_i].paid_on, seg_start)
            days = (seg_end - seg_start).days
            if days > 0:
                base = unpaid + capitalised
                amt = base * rate / Decimal(100) * Decimal(days) / Decimal(365)
                month_interest += amt
                periods.append(Period(seg_start, seg_end, days, rnd(base), rate, rnd(amt)))
            if seg_end < rest_end and pay_i < len(later):
                unpaid = max(unpaid - later[pay_i].amount, Decimal("0"))
                pay_i += 1
            seg_start = seg_end
        capitalised += month_interest  # monthly rest: this month's interest joins the base
        rest_start = rest_end
    total = rnd(capitalised)
    last = periods[-1].end - timedelta(days=1) if periods else as_of
    note = (
        f"Compound interest with monthly rests at 3 x RBI Bank Rate (MSMED Act s.16), "
        f"from {interest_from:%d %b %Y} to {last:%d %b %Y}."
    )
    return InterestResult(total, rnd(unpaid), rnd(unpaid + total), periods, interest_from, last, note)


def interest_for_invoice(inv: Invoice, interest_from: date | None, as_of: date) -> InterestResult:
    if interest_from is None:
        return InterestResult(Decimal("0.00"), rnd(inv.billed_net), rnd(inv.billed_net), [], None, None, "Not accepted yet (open dispute).")
    return statutory_interest(inv.billed_net, interest_from, as_of, inv.payments)
