from datetime import date

from duespilot.ladder import BuyerSituation, Hold, Step, decide

T = date(2026, 12, 28)


def sit(**kw):
    base = dict(buyer_id="B", as_of=T, max_days_overdue=10, covered_unpaid=True, uncovered_unpaid=False, interest_only=False,
                has_open_dispute=False, strategic=False, is_company=True)
    base.update(kw)
    return BuyerSituation(**base)


def test_first_contact_is_friendly_even_if_very_late():
    d = decide(sit(max_days_overdue=150))
    assert d.recommended == Step.FRIENDLY and d.allowed == [Step.FRIENDLY]


def test_no_skipping():
    assert decide(sit(max_days_overdue=150, last_step=Step.FIRM, last_step_on=date(2026, 12, 1))).recommended == Step.TAX_NOTE


def test_gentler_option_only():
    d = decide(sit(max_days_overdue=80, last_step=Step.TAX_NOTE, last_step_on=date(2026, 12, 1)))
    assert d.recommended == Step.LEGAL_NOTICE and d.allowed == [Step.LEGAL_NOTICE, Step.TAX_NOTE]


def test_recent_contact_holds():
    assert decide(sit(last_step=Step.FRIENDLY, last_step_on=date(2026, 12, 25))).recommended == Hold.RECENT


def test_future_promise_holds_and_broken_promise_escalates():
    assert decide(sit(promise_date=date(2027, 1, 5), last_step=Step.FIRM, last_step_on=date(2026, 12, 1))).recommended == Hold.PROMISE
    d = decide(sit(max_days_overdue=30, promise_date=date(2026, 12, 20), last_step=Step.FIRM, last_step_on=date(2026, 12, 1)))
    assert d.recommended == Step.TAX_NOTE


def test_strategic_capped_unless_override():
    s = dict(max_days_overdue=120, last_step=Step.FIRM, last_step_on=date(2026, 12, 1), strategic=True)
    assert decide(sit(**s)).recommended == Step.FIRM
    assert decide(sit(**s, owner_override_strategic=True)).recommended == Step.TAX_NOTE


def test_uncovered_only_contract_reminders():
    d = decide(sit(covered_unpaid=False, uncovered_unpaid=True, max_days_overdue=200, last_step=Step.FIRM, last_step_on=date(2026, 12, 1)))
    assert d.recommended == Step.FIRM


def test_odr_needs_expired_notice():
    assert decide(sit(max_days_overdue=200, last_step=Step.LEGAL_NOTICE, last_step_on=date(2026, 12, 20))).recommended == Hold.NOTICE_PERIOD
    assert decide(sit(max_days_overdue=200, last_step=Step.LEGAL_NOTICE, last_step_on=date(2026, 12, 1))).recommended == Step.ODR


def test_interest_only_starts_at_claim_letter():
    d = decide(sit(covered_unpaid=False, interest_only=True, max_days_overdue=70))
    assert d.recommended == Step.FIRM and d.allowed == [Step.FIRM]


def test_dispute_only_and_nothing_due():
    assert decide(sit(covered_unpaid=False, has_open_dispute=True)).recommended == Hold.DISPUTE
    assert decide(sit(covered_unpaid=False)).recommended == Hold.NOTHING_DUE
