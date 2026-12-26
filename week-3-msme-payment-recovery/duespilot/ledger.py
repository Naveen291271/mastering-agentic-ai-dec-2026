"""Load a Tally-style receivables export (Excel: Bills / Receipts / Parties) into validated models.

Bad rows are never silently dropped: each one is quarantined with a plain-English reason that the UI shows
("Row 14: Bill Amount is empty"), so the owner can fix the source data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO

import pandas as pd
from pydantic import ValidationError

from duespilot.models import Buyer, Invoice, Payment, Relationship

REQUIRED_BILLS = ["Date", "Ref. No.", "Party's Name", "Delivery Date", "Bill Amount"]
REQUIRED_RECEIPTS = ["Date", "Against Ref.", "Amount"]
REQUIRED_PARTIES = ["Party's Name", "Contact Person", "Email"]


@dataclass
class RowIssue:
    sheet: str
    row: int  # spreadsheet row number (header = 1)
    ref: str
    problem: str


@dataclass
class LedgerLoad:
    buyers: list[Buyer] = field(default_factory=list)
    invoices: list[Invoice] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)
    fatal: str | None = None

    @property
    def ok(self) -> bool:
        return self.fatal is None


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and not v.strip()) or v is pd.NaT


def _date(v) -> date | None:
    if _blank(v):
        return None
    if isinstance(v, datetime | pd.Timestamp):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{s}' is not a date (use DD-MM-YYYY)")


def _money(v) -> Decimal:
    if _blank(v):
        return Decimal("0")
    try:
        return Decimal(str(v).replace(",", "").replace("₹", "").strip())
    except InvalidOperation as e:
        raise ValueError(f"'{v}' is not an amount") from e


def _yn(v) -> bool:
    return str(v).strip().upper() in {"Y", "YES", "TRUE", "1"}


def load_excel(src: str | Path | IO[bytes]) -> LedgerLoad:
    out = LedgerLoad()
    try:
        sheets = pd.read_excel(src, sheet_name=None)
    except Exception as e:
        out.fatal = f"Could not read the file as Excel ({type(e).__name__}). Upload the Tally export (.xlsx) with Bills, Receipts and Parties sheets."
        return out
    missing_sheets = [s for s in ("Bills", "Parties") if s not in sheets]
    if missing_sheets:
        out.fatal = f"Missing sheet(s): {', '.join(missing_sheets)}. Expected sheets: Bills, Receipts (optional), Parties."
        return out
    bills, parties = sheets["Bills"], sheets["Parties"]
    receipts = sheets.get("Receipts", pd.DataFrame(columns=REQUIRED_RECEIPTS))
    for name, df, req in (("Bills", bills, REQUIRED_BILLS), ("Parties", parties, REQUIRED_PARTIES), ("Receipts", receipts, REQUIRED_RECEIPTS)):
        miss = [c for c in req if c not in df.columns]
        if miss:
            out.fatal = f"Sheet '{name}' is missing column(s): {', '.join(miss)}."
            return out

    # Parties -> buyers
    name_to_id: dict[str, str] = {}
    for i, r in parties.iterrows():
        rown = int(i) + 2
        try:
            # stable identity: Buyer ID if given, else derived from the party name (never from the row position,
            # which would mix up history and promises if the sheet is re-sorted)
            bid = (str(r.get("Buyer ID")).strip() if not _blank(r.get("Buyer ID"))
                   else "P-" + "".join(ch for ch in str(r["Party's Name"]).upper() if ch.isalnum())[:24])
            rel = str(r.get("Relationship", "regular")).strip().lower()
            b = Buyer(buyer_id=bid, name=str(r["Party's Name"]).strip(), contact_name=str(r["Contact Person"]).strip(),
                      contact_role=str(r.get("Designation", "") or "").strip() or "Accounts Payable",
                      email=str(r["Email"]).strip(), finance_email=str(r.get("Finance Email", "") or "").strip(),
                      phone=str(r.get("Phone", "") or "").strip(), city=str(r.get("City", "") or "").strip(),
                      segment=str(r.get("Segment", "") or "").strip(),
                      relationship=Relationship(rel) if rel in {"strategic", "regular"} else Relationship.regular,
                      is_company=True if _blank(r.get("Company")) else _yn(r.get("Company")))
            out.buyers.append(b)
            name_to_id[b.name.lower()] = b.buyer_id
        except (ValidationError, ValueError, KeyError) as e:
            out.issues.append(RowIssue("Parties", rown, str(r.get("Party's Name", "")), _err(e)))

    # Receipts grouped by invoice ref
    pays: dict[str, list[Payment]] = {}
    for i, r in receipts.iterrows():
        rown = int(i) + 2
        try:
            ref = str(r["Against Ref."]).strip()
            d, amt = _date(r["Date"]), _money(r["Amount"])
            if d is None:
                raise ValueError("receipt Date is empty")
            pays.setdefault(ref, []).append(Payment(paid_on=d, amount=amt, reference=str(r.get("Ref.", "") or "")))
        except (ValidationError, ValueError) as e:
            out.issues.append(RowIssue("Receipts", rown, str(r.get("Against Ref.", "")), _err(e)))

    seen: set[str] = set()
    for i, r in bills.iterrows():
        rown = int(i) + 2
        ref = str(r.get("Ref. No.", "")).strip()
        try:
            if not ref or ref.lower() == "nan":
                raise ValueError("Ref. No. (invoice number) is empty")
            if ref in seen:
                raise ValueError("duplicate invoice number")
            party = str(r["Party's Name"]).strip()
            bid = name_to_id.get(party.lower())
            if not bid:
                raise ValueError(f"party '{party}' is not in the Parties sheet")
            inv_date, deliv = _date(r["Date"]), _date(r["Delivery Date"])
            if inv_date is None:
                raise ValueError("bill Date is empty")
            if deliv is None:
                raise ValueError("Delivery Date is empty (needed to work out acceptance)")
            amount = _money(r["Bill Amount"])
            if amount <= 0:
                raise ValueError("Bill Amount must be more than zero")
            written = _yn(r.get("Written Agreement", "N"))
            cd = r.get("Credit Days")
            inv = Invoice(invoice_no=ref, buyer_id=bid, invoice_date=inv_date, delivery_date=deliv, amount=amount,
                          written_agreement=written, agreed_credit_days=None if _blank(cd) else int(float(cd)),
                          objection_raised_on=_date(r.get("Objection Raised On")),
                          objection_resolved_on=_date(r.get("Objection Resolved On")),
                          objection_note="" if _blank(r.get("Objection Note")) else str(r.get("Objection Note")),
                          credit_note_amount=_money(r.get("Credit Note")), payments=pays.get(ref, []),
                          po_number="" if _blank(r.get("PO No.")) else str(r.get("PO No.")),
                          description="" if _blank(r.get("Description")) else str(r.get("Description")))
            out.invoices.append(inv)
            pays.pop(ref, None)  # only after the bill validated; receipts of rejected bills stay reported
            seen.add(ref)
        except (ValidationError, ValueError, KeyError) as e:
            out.issues.append(RowIssue("Bills", rown, ref, _err(e)))
    for ref, ps in pays.items():
        out.issues.append(RowIssue("Receipts", 0, ref, f"{len(ps)} receipt(s) point to invoice '{ref}', which is not in Bills"))
    return out


def _err(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(str(x) for x in err['loc']) or 'row'}: {err['msg']}" for err in e.errors())
    return str(e)
