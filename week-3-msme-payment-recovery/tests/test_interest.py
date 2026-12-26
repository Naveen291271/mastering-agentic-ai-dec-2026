from datetime import date
from decimal import Decimal

from duespilot.interest import add_months, bank_rate_on, statutory_interest
from duespilot.models import Payment


def test_hand_calculation_two_months():
    r = statutory_interest(Decimal("100000"), date(2026, 1, 1), date(2026, 2, 28))
    # Jan: 100000*16.5%*31/365 = 1401.37 ; Feb: 101401.37*16.5%*28/365 = 1283.49 -> 2684.86
    assert r.interest == Decimal("2684.86")


def test_bank_rate_history():
    assert bank_rate_on(date(2026, 6, 1)) == Decimal("5.5")
    assert bank_rate_on(date(2026, 10, 7)) == Decimal("5.75")
    assert bank_rate_on(date(2026, 12, 4)) == Decimal("6.25")


def test_rate_changes_apply_per_rest():
    r = statutory_interest(Decimal("100000"), date(2026, 9, 20), date(2026, 12, 28))
    assert [p.annual_rate_pct for p in r.periods] == [Decimal("16.5"), Decimal("17.25"), Decimal("17.25"), Decimal("18.75")]


def test_part_payment_reduces_base_mid_month():
    r = statutory_interest(Decimal("100000"), date(2026, 1, 1), date(2026, 1, 31), [Payment(paid_on=date(2026, 1, 16), amount=Decimal("50000"))])
    assert r.periods[0].days == 15 and r.periods[1].base == Decimal("50000.00")
    assert r.principal_outstanding == Decimal("50000.00")


def test_fully_paid_before_start_means_no_interest():
    r = statutory_interest(Decimal("1000"), date(2026, 3, 1), date(2026, 5, 1), [Payment(paid_on=date(2026, 2, 1), amount=Decimal("1000"))])
    assert r.interest == 0


def test_interest_stops_when_paid():
    a = statutory_interest(Decimal("100000"), date(2026, 1, 1), date(2026, 12, 1), [Payment(paid_on=date(2026, 2, 1), amount=Decimal("100000"))])
    b = statutory_interest(Decimal("100000"), date(2026, 1, 1), date(2026, 1, 31))
    assert a.interest == b.interest


def test_add_months_clamps_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
