"""An INDEPENDENT second implementation of the law, written straight from the statute text, used to grade
the production code (differential testing). Deliberately different algorithms:

- eligibility: plain if/else straight from the MSMED Act wording (no shared helpers with duespilot.rules);
- interest: a day-by-day loop (production code slices periods). If both agree on hundreds of random invoices,
  we can trust the numbers.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

import yaml

from duespilot.config import ROOT

RATES = sorted((r["effective_from"], Decimal(str(r["bank_rate"]))) for r in yaml.safe_load((ROOT / "config/bank_rate.yaml").read_text())["rates"])


def bank_rate(d: date) -> Decimal:
    return [r for eff, r in RATES if eff <= d][-1]


def month_add(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def oracle_assess(profile: dict, inv: dict, today: date) -> dict:
    covered = (profile["category"] in ("micro", "small") and profile["activity"] != "trading"
               and min(inv["invoice_date"], inv["delivery_date"]) >= profile["udyam_registered_on"])
    obj, res = inv.get("objection_raised_on"), inv.get("objection_resolved_on")
    if obj and (obj - inv["delivery_date"]).days <= 15:
        if res is None:
            return {"covered": covered, "status": "disputed", "due_date": None, "outstanding": None}
        accepted = res
    else:
        accepted = inv["delivery_date"]
    if inv.get("written_agreement"):
        days = min(inv["agreed_credit_days"], 45) if covered else inv["agreed_credit_days"]
    else:
        days = 15 if covered else (inv.get("agreed_credit_days") or 15)
    due = accepted + timedelta(days=days)
    paid = sum((p[1] for p in inv.get("payments", []) if p[0] <= today), Decimal(0))
    owed = max(inv["amount"] - inv.get("credit_note", Decimal(0)) - paid, Decimal(0))
    if owed == 0:
        last = max(p[0] for p in inv["payments"] if p[0] <= today)
        status = "paid_late" if last > due else "paid_on_time"
    else:
        status = "overdue" if today > due else "not_due"
    return {"covered": covered, "status": status, "due_date": due, "outstanding": owed}


def oracle_interest(principal: Decimal, start: date, today: date, payments: list[tuple[date, Decimal]]) -> Decimal:
    """Day-by-day: each day accrues (principal + capitalised) x rate/365; capitalise at each monthly anniversary."""
    p = principal - sum((a for d, a in payments if d < start), Decimal(0))
    if p <= 0 or start > today:
        return Decimal("0.00")
    cap = Decimal(0)
    month_acc = Decimal(0)
    k = 1
    next_rest = month_add(start, 1)
    rest_start = start
    d = start
    while d <= today and p > 0:
        p -= sum((a for pd_, a in payments if pd_ == d), Decimal(0))
        if p <= 0:
            break
        rate = bank_rate(rest_start) * 3
        month_acc += (p + cap) * rate / Decimal(100) / Decimal(365)
        d += timedelta(days=1)
        if d == next_rest:
            cap += month_acc
            month_acc = Decimal(0)
            k += 1
            rest_start = next_rest
            next_rest = month_add(start, k)
    return (cap + month_acc).quantize(Decimal("0.01"))
