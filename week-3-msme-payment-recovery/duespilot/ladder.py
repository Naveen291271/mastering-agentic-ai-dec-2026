"""Escalation ladder: which follow-up step is *allowed* for a buyer this week.

Rules decide the allowed steps; the AI strategist may only choose within them (and only ever gentler,
never harsher). This keeps the agent explainable and impossible to "go rogue" (e.g. jump straight to a
legal notice on a key customer).

Ladder:  1 friendly reminder -> 2 firm reminder (mentions statutory interest)
         -> 3 tax-deduction note to the buyer's finance team (Income-tax Act 2025 s.37(2)(g))
         -> 4 legal notice draft (MSMED Act s.15-17, 15 days to pay)
         -> 5 ODR reference pack (MSMED Act s.18, filed by the owner on the MSME ODR portal)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import IntEnum, StrEnum

from duespilot import config as C


class Step(IntEnum):
    NONE = 0
    FRIENDLY = 1
    FIRM = 2
    TAX_NOTE = 3
    LEGAL_NOTICE = 4
    ODR = 5


STEP_LABEL = {
    Step.NONE: "No action",
    Step.FRIENDLY: "Friendly reminder",
    Step.FIRM: "Firm reminder",
    Step.TAX_NOTE: "Tax-deduction note to finance",
    Step.LEGAL_NOTICE: "Legal notice (draft)",
    Step.ODR: "ODR complaint pack",
}


class Hold(StrEnum):
    DISPUTE = "hold_dispute"
    PROMISE = "hold_promise"
    RECENT = "hold_recent_contact"
    NOTICE_PERIOD = "hold_notice_period"
    NOTHING_DUE = "nothing_due"


HOLD_LABEL = {
    Hold.DISPUTE: "On hold: only disputed invoices; resolve the dispute first",
    Hold.PROMISE: "On hold: buyer promised to pay; waiting for the promised date",
    Hold.RECENT: "On hold: you contacted this buyer in the last 7 days",
    Hold.NOTICE_PERIOD: "On hold: legal notice period (15 days) still running",
    Hold.NOTHING_DUE: "Nothing to chase",
}


@dataclass
class BuyerSituation:
    buyer_id: str
    as_of: date
    max_days_overdue: int  # across chaseable invoices
    covered_unpaid: bool  # any MSMED-covered invoice with unpaid principal that is overdue
    uncovered_unpaid: bool  # overdue but not covered (contract reminders only)
    interest_only: bool  # covered invoices fully paid late, interest still due, nothing else unpaid
    has_open_dispute: bool
    strategic: bool
    is_company: bool
    last_step: Step = Step.NONE
    last_step_on: date | None = None
    promise_date: date | None = None
    promise_kept: bool | None = None
    owner_override_strategic: bool = False


@dataclass
class Decision:
    recommended: Step | Hold
    allowed: list[Step | Hold]
    reasons: list[str] = field(default_factory=list)
    caps: list[str] = field(default_factory=list)

    @property
    def is_hold(self) -> bool:
        return isinstance(self.recommended, Hold)


def target_by_days(days: int) -> Step:
    t = Step.NONE
    for step, threshold in (("friendly", Step.FRIENDLY), ("firm", Step.FIRM), ("tax_note", Step.TAX_NOTE),
                            ("legal_notice", Step.LEGAL_NOTICE), ("odr", Step.ODR)):
        if days >= C.LADDER_DAYS[step]:
            t = threshold
    return t


def decide(s: BuyerSituation) -> Decision:
    reasons: list[str] = []
    caps: list[str] = []
    if not (s.covered_unpaid or s.uncovered_unpaid or s.interest_only):
        if s.has_open_dispute:
            return Decision(Hold.DISPUTE, [Hold.DISPUTE], ["All overdue invoices for this buyer are under dispute."])
        return Decision(Hold.NOTHING_DUE, [Hold.NOTHING_DUE], ["No overdue invoices."])

    # Recently contacted -> wait (never chase twice in a week)
    if s.last_step_on and (s.as_of - s.last_step_on).days < C.MIN_GAP_DAYS_BETWEEN_STEPS:
        return Decision(Hold.RECENT, [Hold.RECENT], [f"Last contacted on {s.last_step_on:%d %b %Y}; wait at least {C.MIN_GAP_DAYS_BETWEEN_STEPS} days."])

    # Promise to pay still in the future -> wait
    broken_promise = False
    if s.promise_date:
        if s.promise_date >= s.as_of and s.promise_kept is not True:
            return Decision(Hold.PROMISE, [Hold.PROMISE, Step(max(s.last_step, Step.FRIENDLY))],
                            [f"Buyer promised to pay by {s.promise_date:%d %b %Y}."])
        if s.promise_date < s.as_of and s.promise_kept is not True:
            broken_promise = True
            reasons.append(f"Buyer promised to pay by {s.promise_date:%d %b %Y} but has not paid.")

    target = target_by_days(s.max_days_overdue)
    reasons.append(f"Oldest overdue invoice is {s.max_days_overdue} days past due -> ladder suggests '{STEP_LABEL[target]}'.")
    nxt = Step(min(int(s.last_step) + 1, int(Step.ODR)))
    if broken_promise:
        rec = nxt  # policy: a broken promise always moves the buyer one step up the ladder (still no skipping)
        reasons.append("A broken promise moves the buyer up one step.")
    else:
        rec = Step(min(int(target), int(nxt)))
        if target > nxt:
            caps.append(f"No skipping steps: last step was '{STEP_LABEL[s.last_step]}', so the next is '{STEP_LABEL[nxt]}'.")

    # Not covered by the MSMED Act -> only contractual reminders
    if not s.covered_unpaid and not s.interest_only and rec > Step.FIRM:
        rec = Step.FIRM
        caps.append("Not protected by the MSMED Act: only friendly/firm reminders (no statutory interest, tax note or legal steps).")
    # Interest-only claims: the tax lever no longer applies (deduction is allowed once paid)
    if s.interest_only and not s.covered_unpaid and rec == Step.TAX_NOTE:
        rec = Step.LEGAL_NOTICE if target >= Step.LEGAL_NOTICE else Step.FIRM
        caps.append("Principal already paid: the tax-deduction note does not apply; interest is claimed directly.")
    # Strategic buyers stay gentle unless the owner overrides
    if s.strategic and not s.owner_override_strategic and rec > Step.FIRM:
        rec = Step.FIRM
        caps.append("Strategic buyer: kept at a firm reminder (owner can override).")
    # ODR only after a legal notice whose 15-day period has run out
    if rec == Step.ODR:
        if s.last_step < Step.LEGAL_NOTICE:
            rec = Step.LEGAL_NOTICE
        elif s.last_step_on is None or (s.as_of - s.last_step_on).days < C.LEGAL_NOTICE_WAIT_DAYS:  # unknown date = still waiting
            when = f"on {s.last_step_on:%d %b %Y}" if s.last_step_on else "(date unknown)"
            return Decision(Hold.NOTICE_PERIOD, [Hold.NOTICE_PERIOD], reasons + [f"Legal notice sent {when}; 15-day period still running."])
    if rec == Step.NONE:
        rec = Step.FRIENDLY
    # Interest-only claims (everything paid, but late): a "friendly reminder" about ₹0 makes no sense,
    # so the first message is the interest claim itself (firm reminder wording).
    if s.interest_only and not s.covered_unpaid and not s.uncovered_unpaid and rec < Step.FIRM:
        rec = Step.FIRM
        caps.append("Everything is paid, only statutory interest is due: the first message is the interest claim.")
    if s.has_open_dispute:
        reasons.append("Disputed invoices are excluded from this follow-up.")

    allowed: list[Step | Hold] = [rec]
    gentler = Step(rec - 1) if rec > Step.FRIENDLY else None
    only_interest = s.interest_only and not s.covered_unpaid and not s.uncovered_unpaid
    if gentler and not (only_interest and gentler in (Step.FRIENDLY, Step.TAX_NOTE)):
        allowed.append(gentler)  # the AI may choose one step gentler, never harsher
    return Decision(rec, allowed, reasons, caps)
