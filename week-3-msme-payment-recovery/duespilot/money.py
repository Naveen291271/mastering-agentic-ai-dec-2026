"""Rupee helpers: exact Decimal maths and Indian number formatting (₹4,80,000.00)."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def rnd(x) -> Decimal:
    return D(x).quantize(PAISA, rounding=ROUND_HALF_UP)


def inr(x, paise: bool = False) -> str:
    """Format in the Indian system: 1234567.5 -> ₹12,34,568 (or ₹12,34,567.50 with paise)."""
    v = rnd(x)
    neg = v < 0
    v = abs(v)
    whole, frac = f"{v:.2f}".split(".")
    if not paise and frac != "00":
        whole = str(int(Decimal(whole) + (1 if int(frac) >= 50 else 0)))
    last3, rest = whole[-3:], whole[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    s = ",".join(groups + [last3]) if groups else last3
    s = f"₹{s}" + (f".{frac}" if paise else "")
    return f"-{s}" if neg else s
