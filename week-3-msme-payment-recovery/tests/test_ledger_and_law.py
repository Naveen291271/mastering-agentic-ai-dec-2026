import io

import pandas as pd

from duespilot import config as C
from duespilot.law.search import get_section, search_law
from duespilot.ledger import load_excel


def _xlsx(bills, parties, receipts=None) -> io.BytesIO:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pd.DataFrame(bills).to_excel(xw, sheet_name="Bills", index=False)
        pd.DataFrame(parties).to_excel(xw, sheet_name="Parties", index=False)
        pd.DataFrame(receipts or [], columns=["Date", "Against Ref.", "Amount"]).to_excel(xw, sheet_name="Receipts", index=False)
    buf.seek(0)
    return buf


def test_sample_ledger_loads_cleanly():
    ld = load_excel(C.SYNTHETIC_DIR / "sri_lakshmi_ledger_dec2026.xlsx")
    assert ld.ok and len(ld.invoices) == 65 and len(ld.buyers) == 19 and not ld.issues


def test_bad_rows_are_quarantined_with_reasons():
    parties = [{"Party's Name": "Acme", "Contact Person": "A", "Email": "a@x.example.in"}]
    bills = [
        {"Date": "2026-10-01", "Ref. No.": "INV1", "Party's Name": "Acme", "Delivery Date": "2026-10-02", "Bill Amount": 1000},
        {"Date": "2026-10-01", "Ref. No.": "INV2", "Party's Name": "Ghost", "Delivery Date": "2026-10-02", "Bill Amount": 1000},
        {"Date": "2026-10-01", "Ref. No.": "INV3", "Party's Name": "Acme", "Delivery Date": "", "Bill Amount": 1000},
        {"Date": "2026-10-01", "Ref. No.": "INV1", "Party's Name": "Acme", "Delivery Date": "2026-10-02", "Bill Amount": 1000},
        {"Date": "not a date", "Ref. No.": "INV4", "Party's Name": "Acme", "Delivery Date": "2026-10-02", "Bill Amount": -5},
    ]
    ld = load_excel(_xlsx(bills, parties))
    assert ld.ok and [i.invoice_no for i in ld.invoices] == ["INV1"]
    problems = " | ".join(i.problem for i in ld.issues)
    assert "not in the Parties sheet" in problems and "Delivery Date is empty" in problems and "duplicate" in problems


def test_missing_sheet_or_column_is_fatal_with_message():
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pd.DataFrame([{"a": 1}]).to_excel(xw, sheet_name="Bills", index=False)
    buf.seek(0)
    ld = load_excel(buf)
    assert not ld.ok and "Parties" in ld.fatal
    assert not load_excel(io.BytesIO(b"not excel")).ok


def test_law_search_offline_fallback_and_exact_lookup():
    hits, found = search_law("interest compound monthly rests three times bank rate", allow_remote=False)
    assert found and hits[0].source == "bm25" and "s.16" in hits[0].cite
    assert get_section("MSMED Act 2006, s.18") is not None
    assert get_section("Income-tax Act 2025, s.37(2)(g)") is not None
