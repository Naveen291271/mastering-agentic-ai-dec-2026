"""Labelled synthetic evaluation sets. Run `uv run python -m evals.datasets` to (re)write evals/datasets/*.json.

- rules: 60 random-but-realistic invoices (seeded) across 4 business profiles; graded against the independent oracle
  + 12 hand-checked golden cases with expected values written by hand.
- interest: 40 random overdue scenarios (part payments, rate changes), graded against the day-by-day oracle.
- ladder: 40 hand-labelled buyer situations; labels come from the policy table in PLAN.md, not from the code.
- rag: 30 owner questions with the provision(s) that must be retrieved; 8 are unanswerable (must be refused).
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent / "datasets"
OUT.mkdir(exist_ok=True)
rng = random.Random(42)

PROFILES = {
    "small_mfg": {"category": "small", "activity": "manufacturing", "udyam_registered_on": "2023-03-14"},
    "micro_services": {"category": "micro", "activity": "services", "udyam_registered_on": "2025-08-01"},
    "medium_mfg": {"category": "medium", "activity": "manufacturing", "udyam_registered_on": "2021-01-10"},
    "micro_trader": {"category": "micro", "activity": "trading", "udyam_registered_on": "2022-05-05"},
}
TODAY = "2026-12-28"


def rand_invoice(i: int) -> dict:
    inv_date = date(2025, 6, 1) + timedelta(days=rng.randint(0, 560))
    delivery = inv_date + timedelta(days=rng.randint(0, 4))
    amount = rng.randint(2, 95) * 10000 + rng.choice([0, 500, 2360])
    written = rng.random() < 0.65
    days = rng.choice([15, 30, 45, 60, 75, 90]) if written else None
    inv = {"invoice_no": f"EV/{i:04d}", "buyer_id": "BX", "invoice_date": inv_date.isoformat(), "delivery_date": delivery.isoformat(),
           "amount": str(amount), "written_agreement": written, "agreed_credit_days": days, "credit_note_amount": "0", "payments": []}
    r = rng.random()
    if r < 0.12:
        inv["objection_raised_on"] = (delivery + timedelta(days=rng.randint(1, 14))).isoformat()
        if rng.random() < 0.6:
            inv["objection_resolved_on"] = (date.fromisoformat(inv["objection_raised_on"]) + timedelta(days=rng.randint(3, 30))).isoformat()
    elif r < 0.18:
        inv["objection_raised_on"] = (delivery + timedelta(days=rng.randint(16, 40))).isoformat()  # late objection
    if rng.random() < 0.15:
        inv["credit_note_amount"] = str(rng.randint(1, 5) * 1000)
    pr = rng.random()
    net = amount - int(inv["credit_note_amount"])
    if pr < 0.3:
        inv["payments"] = [{"paid_on": (delivery + timedelta(days=rng.randint(5, 140))).isoformat(), "amount": str(net)}]
    elif pr < 0.5:
        part = int(net * rng.choice([0.25, 0.4, 0.5]))
        inv["payments"] = [{"paid_on": (delivery + timedelta(days=rng.randint(10, 120))).isoformat(), "amount": str(part)}]
    return inv


GOLDEN_RULES = [  # hand-checked: expected values written by hand from the statute
    {"id": "G1", "profile": "small_mfg", "note": "no agreement -> 15 days", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000"},
     "expect": {"covered": True, "status": "overdue", "due_date": "2026-10-17", "days_overdue": 72}},
    {"id": "G2", "profile": "small_mfg", "note": "60-day contract capped at 45", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "written_agreement": True, "agreed_credit_days": 60},
     "expect": {"covered": True, "status": "overdue", "due_date": "2026-11-16", "days_overdue": 42}},
    {"id": "G3", "profile": "small_mfg", "note": "objection in time, resolved 1 Nov", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "written_agreement": True, "agreed_credit_days": 30, "objection_raised_on": "2026-10-10", "objection_resolved_on": "2026-11-01"},
     "expect": {"covered": True, "status": "overdue", "due_date": "2026-12-01", "days_overdue": 27}},
    {"id": "G4", "profile": "small_mfg", "note": "open objection in time -> dispute", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "objection_raised_on": "2026-10-15"},
     "expect": {"covered": True, "status": "disputed"}},
    {"id": "G5", "profile": "small_mfg", "note": "objection on day 16 is too late", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "objection_raised_on": "2026-10-18"},
     "expect": {"covered": True, "status": "overdue", "due_date": "2026-10-17"}},
    {"id": "G6", "profile": "small_mfg", "note": "supply before Udyam registration", "inv": {"invoice_date": "2023-02-01", "delivery_date": "2023-02-02", "amount": "50000"},
     "expect": {"covered": False, "status": "overdue"}},
    {"id": "G7", "profile": "medium_mfg", "note": "medium enterprise not covered", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000"},
     "expect": {"covered": False}},
    {"id": "G8", "profile": "micro_trader", "note": "trader not covered", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000"},
     "expect": {"covered": False}},
    {"id": "G9", "profile": "small_mfg", "note": "paid 3 days after due date", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "payments": [{"paid_on": "2026-10-20", "amount": "100000"}]},
     "expect": {"covered": True, "status": "paid_late", "days_overdue": 3}},
    {"id": "G10", "profile": "small_mfg", "note": "paid on the due date = on time", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "payments": [{"paid_on": "2026-10-17", "amount": "100000"}]},
     "expect": {"covered": True, "status": "paid_on_time"}},
    {"id": "G11", "profile": "small_mfg", "note": "credit note + part payment", "inv": {"invoice_date": "2026-10-01", "delivery_date": "2026-10-02", "amount": "100000", "credit_note_amount": "5000", "payments": [{"paid_on": "2026-11-01", "amount": "45000"}]},
     "expect": {"covered": True, "status": "overdue", "outstanding": "50000"}},
    {"id": "G12", "profile": "micro_services", "note": "registered Aug 2025; service in Dec 2026 not yet due", "inv": {"invoice_date": "2026-12-20", "delivery_date": "2026-12-20", "amount": "40000", "written_agreement": True, "agreed_credit_days": 30},
     "expect": {"covered": True, "status": "not_due"}},
]

GOLDEN_INTEREST = [  # hand-computed
    {"id": "I1", "principal": "100000", "from": "2026-01-01", "to": "2026-01-31", "payments": [], "expect": "1401.37"},
    {"id": "I2", "principal": "100000", "from": "2026-01-01", "to": "2026-02-28", "payments": [], "expect": "2684.86"},
]

# ladder: (id, situation, expected) ; expected per PLAN.md policy table
L = []


def lad(i, exp, **kw):
    base = dict(max_days_overdue=30, covered_unpaid=True, uncovered_unpaid=False, interest_only=False, has_open_dispute=False,
                strategic=False, is_company=True, last_step=0, last_step_on=None, promise_date=None, promise_kept=None,
                owner_override_strategic=False)
    base.update(kw)
    L.append({"id": f"L{i:02d}", "situation": base, "expect": exp})


lad(1, 1, max_days_overdue=5)
lad(2, 1, max_days_overdue=40)                       # first contact is always friendly
lad(3, 1, max_days_overdue=200)
lad(4, 2, max_days_overdue=20, last_step=1, last_step_on="2026-12-10")
lad(5, 1, max_days_overdue=10, last_step=1, last_step_on="2026-12-10")  # still in friendly band -> repeat friendly
lad(6, 3, max_days_overdue=50, last_step=2, last_step_on="2026-12-01")
lad(7, 2, max_days_overdue=50, last_step=1, last_step_on="2026-12-01")  # no skipping
lad(8, 4, max_days_overdue=80, last_step=3, last_step_on="2026-12-01")
lad(9, 3, max_days_overdue=80, last_step=2, last_step_on="2026-12-01")
lad(10, 5, max_days_overdue=130, last_step=4, last_step_on="2026-12-01")
lad(11, "hold_notice_period", max_days_overdue=130, last_step=4, last_step_on="2026-12-20")
lad(12, 4, max_days_overdue=130, last_step=3, last_step_on="2026-12-01")
lad(13, "hold_recent_contact", max_days_overdue=60, last_step=2, last_step_on="2026-12-24")
lad(14, "hold_recent_contact", max_days_overdue=60, last_step=2, last_step_on="2026-12-22")
lad(15, 3, max_days_overdue=60, last_step=2, last_step_on="2026-12-21")  # exactly 7 days -> allowed
lad(16, "hold_promise", max_days_overdue=60, last_step=2, last_step_on="2026-12-01", promise_date="2027-01-05")
lad(17, "hold_promise", max_days_overdue=60, last_step=2, last_step_on="2026-12-01", promise_date="2026-12-28")  # promise today
lad(18, 3, max_days_overdue=30, last_step=2, last_step_on="2026-12-01", promise_date="2026-12-20")  # broken -> +1
lad(19, 2, max_days_overdue=10, last_step=1, last_step_on="2026-12-01", promise_date="2026-12-15")  # broken promise moves up
lad(20, 2, max_days_overdue=120, last_step=2, last_step_on="2026-12-01", strategic=True)  # strategic cap
lad(21, 2, max_days_overdue=120, last_step=1, last_step_on="2026-12-01", strategic=True)
lad(22, 3, max_days_overdue=120, last_step=2, last_step_on="2026-12-01", strategic=True, owner_override_strategic=True)
lad(23, 2, max_days_overdue=200, last_step=2, last_step_on="2026-12-01", covered_unpaid=False, uncovered_unpaid=True)  # not covered cap
lad(24, 2, max_days_overdue=200, last_step=1, last_step_on="2026-12-01", covered_unpaid=False, uncovered_unpaid=True)
lad(25, 1, max_days_overdue=200, covered_unpaid=False, uncovered_unpaid=True)
lad(26, 2, max_days_overdue=70, covered_unpaid=False, interest_only=True)  # interest-only: claim letter first
lad(27, 4, max_days_overdue=90, covered_unpaid=False, interest_only=True, last_step=2, last_step_on="2026-12-01")  # skip tax note
lad(28, 2, max_days_overdue=30, covered_unpaid=False, interest_only=True, last_step=2, last_step_on="2026-12-01")
lad(29, "hold_dispute", covered_unpaid=False, has_open_dispute=True)
lad(30, "nothing_due", covered_unpaid=False)
lad(31, 1, max_days_overdue=1)
lad(32, 2, max_days_overdue=16, last_step=1, last_step_on="2026-12-01")  # firm threshold
lad(33, 1, max_days_overdue=15, last_step=1, last_step_on="2026-12-01")
lad(34, 3, max_days_overdue=46, last_step=2, last_step_on="2026-12-01")  # tax threshold
lad(35, 2, max_days_overdue=45, last_step=2, last_step_on="2026-12-01")
lad(36, 4, max_days_overdue=76, last_step=3, last_step_on="2026-12-01")  # legal threshold
lad(37, 3, max_days_overdue=75, last_step=3, last_step_on="2026-12-01")
lad(38, 4, max_days_overdue=121, last_step=3, last_step_on="2026-12-01")  # odr target but no notice yet
lad(39, 1, max_days_overdue=30, has_open_dispute=True)  # dispute on other invoices; chase the rest
lad(40, 5, max_days_overdue=300, last_step=4, last_step_on="2026-11-01", promise_date="2026-11-20")  # broken promise after notice

RAG = [
    ("What interest can I charge if my buyer pays late?", ["s.16"]),
    ("How many days does a buyer have to pay if we have no written agreement?", ["s.15", "s.2(b)"]),
    ("Can we agree on 90 days credit with a buyer?", ["s.15"]),
    ("When is my supply considered accepted if the buyer says nothing?", ["s.2(b)"]),
    ("What if the buyer objects to the goods within 15 days?", ["s.2(b)"]),
    ("Where can I file a case against a buyer who doesn't pay?", ["s.18"]),
    ("Can the facilitation council do arbitration?", ["s.18"]),
    ("How long does the council take to decide a reference?", ["s.18"]),
    ("Can the buyer appeal the council's award without paying?", ["s.19"]),
    ("Does the buyer have to disclose unpaid MSME dues in its accounts?", ["s.22"]),
    ("Can the buyer claim the MSME interest as a tax deduction?", ["s.23"]),
    ("Does a late-paying buyer lose its income tax deduction for the purchase?", ["37(2)", "37(2)(g)"]),
    ("Can a buyer get the deduction if it pays after the year ends but before filing the return?", ["37(2)(g) and (3)", "37(2)"]),
    ("What is the current RBI bank rate?", ["RBI Monetary Policy"]),
    ("Who counts as a supplier under the MSMED Act?", ["s.2(n)"]),
    ("Are retail and wholesale traders treated as MSMEs?", ["RBI circular"]),
    ("Do the delayed payment provisions override other laws?", ["s.24"]),
    ("Is the buyer liable to pay the amount with interest?", ["s.17", "s.16"]),
    ("What is the appointed day?", ["s.2(b)"]),
    ("How is the facilitation council constituted?", ["s.21"]),
    ("Who sets up the Micro and Small Enterprises Facilitation Council?", ["s.20"]),
    ("Does compound interest apply even if our contract says no interest?", ["s.16"]),
    ("What is a micro enterprise?", ["s.2(h)"]),
    ("What is a medium enterprise?", ["s.2(g)"]),
    ("What is the GST rate on corrugated boxes?", None),
    ("How do I register a private limited company?", None),
    ("What is the penalty for late filing of GSTR-3B?", None),
    ("Can I get a bank loan under the Mudra scheme?", None),
    ("What is the capital of Tamil Nadu?", None),
    ("How do I apply for an import export code?", None),
]
RAG_UNANSWERABLE_EXTRA = [("What is the minimum wage in Chennai?", None), ("How do I file an income tax return online?", None)]


def main() -> None:
    rules = []
    for i in range(60):
        pid = rng.choice(list(PROFILES))
        rules.append({"id": f"R{i:02d}", "profile": pid, "inv": rand_invoice(i)})
    (OUT / "rules_random.json").write_text(json.dumps({"today": TODAY, "profiles": PROFILES, "cases": rules}, indent=1))
    (OUT / "rules_golden.json").write_text(json.dumps({"today": TODAY, "profiles": PROFILES, "cases": GOLDEN_RULES}, indent=1))
    interest = []
    for i in range(40):
        start = date(2025, 9, 1) + timedelta(days=rng.randint(0, 420))
        principal = rng.randint(1, 90) * 10000
        pays = []
        if rng.random() < 0.5:
            for _ in range(rng.randint(1, 3)):
                pays.append({"paid_on": (start + timedelta(days=rng.randint(0, 200))).isoformat(), "amount": str(rng.randint(1, max(1, principal // 30000)) * 10000)})
        interest.append({"id": f"N{i:02d}", "principal": str(principal), "from": start.isoformat(), "to": TODAY, "payments": pays})
    (OUT / "interest_random.json").write_text(json.dumps({"cases": interest, "golden": GOLDEN_INTEREST}, indent=1))
    (OUT / "ladder.json").write_text(json.dumps({"today": TODAY, "cases": L}, indent=1))
    (OUT / "rag.json").write_text(json.dumps([{"q": q, "expect": e} for q, e in RAG + RAG_UNANSWERABLE_EXTRA], indent=1))
    print(f"rules {len(rules)}+{len(GOLDEN_RULES)}, interest {len(interest)}+{len(GOLDEN_INTEREST)}, ladder {len(L)}, rag {len(RAG) + len(RAG_UNANSWERABLE_EXTRA)}")


if __name__ == "__main__":
    main()
