"""Generate the demo dataset: a fictional Chennai packaging company, its 12 buyers and ~50 invoices.

Everything here is FICTIONAL (names, GSTIN, Udyam number, emails on example.in). Scenarios are hand-designed
so every rule and ladder step appears at least once; amounts and dates are realistic for a small
corrugated-box manufacturer (orders of ₹40k to ₹9.5 lakh incl. 18% GST).

Run:  uv run python data/generate_synthetic.py
Out:  data/synthetic/business.json, sri_lakshmi_ledger_dec2026.xlsx (Bills / Receipts / Parties), history.json
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent / "synthetic"
OUT.mkdir(parents=True, exist_ok=True)
rng = random.Random(20261228)

BUSINESS = {
    "name": "Sri Lakshmi Packaging Industries",
    "udyam_number": "UDYAM-TN-02-0041873",
    "category": "small",
    "activity": "manufacturing",
    "udyam_registered_on": "2023-03-14",
    "city": "Chennai",
    "state": "Tamil Nadu",
    "gstin": "33AQRPL4127M1Z8",
    "owner_name": "Lakshmi Narayanan",
    "phone": "+91 98400 41873",
    "email": "accounts@srilakshmipack.example.in",
    "address": "Plot 41, SIDCO Industrial Estate, Ambattur, Chennai 600098",
}

# buyer_id, name, contact, role, segment, city, relationship, is_company
PARTIES = [
    ("B01", "Kaveri Fresh Foods Pvt Ltd", "Ramesh Iyer", "AP Manager", "Packaged snacks", "Chennai", "regular", True),
    ("B02", "Nilgiri Home Care Ltd", "Priya Menon", "Head - Accounts Payable", "Detergents & home care", "Coimbatore", "strategic", True),
    ("B03", "Marina Pharma Distributors LLP", "Suresh Babu", "Partner - Finance", "Pharma distribution", "Chennai", "regular", True),
    ("B04", "Adyar Electronics Assembly Pvt Ltd", "Anitha Raj", "Purchase Manager", "Electronics assembly", "Chennai", "regular", True),
    ("B05", "Vellore Agro Exports", "Karthik S", "Proprietor", "Agro exports", "Vellore", "regular", False),
    ("B06", "Coimbatore Spinning Mills Ltd", "Venkatesh R", "Finance Controller", "Textiles", "Coimbatore", "regular", True),
    ("B07", "Madurai Sweets & Savouries Pvt Ltd", "Meenakshi Sundaram", "Accounts Executive", "Sweets & savouries", "Madurai", "regular", True),
    ("B08", "Hosur Auto Components Pvt Ltd", "Dinesh Kumar", "AP Lead", "Auto components", "Hosur", "regular", True),
    ("B09", "Pondy Organics Pvt Ltd", "Arul Selvan", "Director", "Organic foods", "Puducherry", "regular", True),
    ("B10", "Trichy Ceramics Ltd", "Bharath Raman", "CFO", "Ceramic tiles", "Tiruchirappalli", "regular", True),
    ("B11", "Salem Steel Fabricators Pvt Ltd", "Gopal Krishnan", "Accounts Head", "Steel fabrication", "Salem", "regular", True),
    ("B12", "Kanchi Silk House", "Lalitha Devi", "Owner", "Silk retail", "Kanchipuram", "regular", False),
    # Buyers already somewhere in the DuesPilot pipeline (actions taken 21-24 Dec, see data/build_demo_seed.py)
    ("B13", "Thanjavur Rice Mills Pvt Ltd", "Sekar Pandian", "Accounts Manager", "Rice milling", "Thanjavur", "regular", True),
    ("B14", "Erode Textiles Pvt Ltd", "Malathi Raman", "Finance Manager", "Home textiles", "Erode", "regular", True),
    ("B15", "Karur Home Linens Ltd", "Prakash Velu", "Purchase Head", "Home linens", "Karur", "regular", True),
    ("B16", "Tirupur Knitwear Exports Pvt Ltd", "Jayanthi Murugan", "CFO", "Knitwear exports", "Tiruppur", "regular", True),
    ("B17", "Vizag Marine Foods Pvt Ltd", "Ravi Teja", "Director - Finance", "Seafood processing", "Visakhapatnam", "regular", True),
    ("B18", "Bengaluru Snacks Co Pvt Ltd", "Shreya Kulkarni", "AP Manager", "Packaged snacks", "Bengaluru", "regular", True),
    ("B19", "Pune Pharma Pack Ltd", "Aniket Deshpande", "Accounts Lead", "Pharma packaging", "Pune", "regular", True),
]

ITEMS = [
    "5-ply corrugated boxes", "3-ply printed cartons", "Die-cut mono cartons", "Export-grade master cartons",
    "Corrugated partition sets", "Printed shipper boxes", "Heavy-duty 7-ply boxes",
]


def d(s: str) -> date:
    return date.fromisoformat(s)


def gst_amount(base: int) -> int:
    return int(round(base * 1.18 / 10) * 10)


bills: list[dict] = []
receipts: list[dict] = []
seq = 0


def bill(buyer, inv_date, delivery_lag, base, written=False, days=None, objection=None, resolved=None,
         note="", credit_note=0, pays=()):
    """Add one invoice. pays = [(date, amount|'full'|fraction)]."""
    global seq
    seq += 1
    inv_no = f"SLP/{'25-26' if d(inv_date) < date(2026, 4, 1) else '26-27'}/{400 + seq:04d}"
    amt = gst_amount(base)
    item = rng.choice(ITEMS)
    qty = rng.randint(8, 60) * 100
    bills.append({
        "Date": d(inv_date), "Ref. No.": inv_no, "Party's Name": dict((p[0], p[1]) for p in PARTIES)[buyer],
        "PO No.": f"PO-{buyer}-{rng.randint(1000, 9999)}", "Delivery Date": d(inv_date) + timedelta(days=delivery_lag),
        "Bill Amount": amt, "Written Agreement": "Y" if written else "N", "Credit Days": days if days is not None else "",
        "Objection Raised On": d(objection) if objection else "", "Objection Resolved On": d(resolved) if resolved else "",
        "Objection Note": note, "Credit Note": credit_note, "Description": f"{item} x {qty:,} nos",
    })
    for pd_, pa in pays:
        val = amt - credit_note if pa == "full" else (int(round((amt - credit_note) * pa)) if isinstance(pa, float) else pa)
        receipts.append({"Date": d(pd_), "Party's Name": bills[-1]["Party's Name"], "Against Ref.": inv_no,
                         "Amount": val, "Mode": rng.choice(["NEFT", "RTGS", "Cheque"]),
                         "Ref.": f"UTR{rng.randint(10**11, 10**12 - 1)}"})
    return inv_no


# ---------------- Scenarios (today = 28 Dec 2026) ----------------
# B01 Kaveri: chronic late payer, ~100-150 days, already got friendly+firm+tax note -> legal notice next
bill("B01", "2026-07-18", 2, 410000, written=True, days=45)
bill("B01", "2026-08-05", 1, 365000, written=True, days=45, pays=[("2026-11-10", 0.4)])
bill("B01", "2026-08-28", 2, 298000, written=True, days=45)
bill("B01", "2026-10-02", 1, 182000, written=True, days=45)
bill("B01", "2026-11-20", 2, 126000, written=True, days=45)  # not due yet
# B02 Nilgiri (strategic): ~60-80 days late -> capped at firm reminder
bill("B02", "2026-08-25", 3, 805000, written=True, days=45)
bill("B02", "2026-09-22", 2, 640000, written=True, days=45)
bill("B02", "2026-10-15", 2, 512000, written=True, days=30, pays=[("2026-12-01", "full")])  # paid late
bill("B02", "2026-12-05", 1, 455000, written=True, days=45)  # not due
# B03 Marina Pharma: promised to pay by 20 Dec, didn't -> broken promise moves up a step
bill("B03", "2026-08-30", 1, 244000, written=True, days=30)
bill("B03", "2026-09-26", 1, 198000, written=True, days=30)
bill("B03", "2026-10-24", 2, 156000, written=True, days=30, pays=[("2026-12-12", 50000)])
# B04 Adyar Electronics: one open dispute (print defect), one resolved objection (acceptance shifts)
bill("B04", "2026-10-10", 2, 336000, objection="2026-10-18", note="Print registration defect on 1,200 cartons")
bill("B04", "2026-09-04", 2, 288000, written=True, days=30, objection="2026-09-12", resolved="2026-10-03",
     note="Short supply of 300 nos; balance supplied 3 Oct", credit_note=8000)
bill("B04", "2026-11-12", 1, 174000, written=True, days=30, objection="2026-12-10",
     note="Late objection (after 15 days) about carton GSM")
# B05 Vellore Agro: good payer
bill("B05", "2026-09-10", 2, 96000, pays=[("2026-09-24", "full")])
bill("B05", "2026-10-21", 1, 132000, pays=[("2026-11-04", "full")])
bill("B05", "2026-12-15", 2, 118000)  # not due (no agreement -> 15 days)
# B06 Coimbatore Spinning: contract says 60 days -> capped at 45; ~50-60 days late -> tax note
bill("B06", "2026-08-08", 3, 545000, written=True, days=60, pays=[("2026-09-30", 200000)])
bill("B06", "2026-09-12", 2, 470000, written=True, days=60)
bill("B06", "2026-10-03", 2, 388000, written=True, days=60)
# B07 Madurai Sweets: everything paid, but late -> interest-only claim
bill("B07", "2026-06-12", 2, 168000, written=True, days=30, pays=[("2026-09-25", "full")])
bill("B07", "2026-07-15", 1, 142000, written=True, days=30, pays=[("2026-10-28", "full")])
bill("B07", "2026-08-20", 2, 121000, written=True, days=30, pays=[("2026-11-30", "full")])
# B08 Hosur Auto: ~20 days late, but you reminded them 3 days ago -> wait
bill("B08", "2026-10-28", 2, 268000, written=True, days=45)
bill("B08", "2026-11-25", 1, 214000, written=True, days=45)
# B09 Pondy Organics: supplies before Udyam registration (Mar 2023) -> not covered; very old
bill("B09", "2022-11-18", 3, 186000)
bill("B09", "2023-01-20", 2, 142000, pays=[("2023-06-15", 60000)])
bill("B09", "2026-11-02", 2, 88000, written=True, days=30)  # covered, overdue ~25 days
# B10 Trichy Ceramics: legal notice sent 18 Dec -> notice period running
bill("B10", "2026-06-20", 2, 620000, written=True, days=45)
bill("B10", "2026-07-22", 2, 435000, written=True, days=45, pays=[("2026-10-05", 150000)])
# B11 Salem Steel: legal notice sent 20 Nov, 15 days passed, still unpaid -> ODR pack
bill("B11", "2026-05-14", 2, 720000, written=True, days=45)
bill("B11", "2026-06-11", 2, 515000, written=True, days=45)
bill("B11", "2026-07-09", 1, 284000, written=True, days=45, pays=[("2026-10-01", 100000)])
# B12 Kanchi Silk House: always on time
bill("B12", "2026-10-06", 1, 52000, pays=[("2026-10-17", "full")])
bill("B12", "2026-11-10", 1, 46000, pays=[("2026-11-22", "full")])
bill("B12", "2026-12-18", 1, 58000)  # not due

# B13 Thanjavur Rice Mills: firm reminder sent 23 Dec -> "Sent, awaiting reply"
bill("B13", "2026-09-18", 2, 236000, written=True, days=30)
bill("B13", "2026-10-14", 2, 172000, written=True, days=30)
# B14 Erode Textiles: tax note sent 22 Dec; buyer promised 6 Jan -> "Promised"
bill("B14", "2026-08-12", 2, 398000, written=True, days=45)
bill("B14", "2026-09-09", 1, 256000, written=True, days=45, pays=[("2026-11-20", 100000)])
# B15 Karur Home Linens: friendly sent 22 Dec; buyer disputes quality -> "Disputed"
bill("B15", "2026-10-30", 2, 148000)
bill("B15", "2026-11-14", 1, 96000)
# B16 Tirupur Knitwear: legal notice approved 24 Dec, waiting for the advocate -> "With advocate"
bill("B16", "2026-07-02", 2, 564000, written=True, days=45)
bill("B16", "2026-08-01", 2, 412000, written=True, days=45, pays=[("2026-10-10", 150000)])
# B17 Vizag Marine Foods: notice ignored; ODR pack approved 24 Dec -> "ODR ready to file"
bill("B17", "2026-05-20", 3, 688000, written=True, days=45)
bill("B17", "2026-06-18", 2, 474000, written=True, days=45)
# B18 Bengaluru Snacks: ODR filed 23 Dec -> "ODR filed"
bill("B18", "2026-04-22", 2, 532000, written=True, days=45)
bill("B18", "2026-05-21", 2, 318000, written=True, days=45)
# B19 Pune Pharma Pack: firm reminder 21 Dec, paid in full 24 Dec -> "Paid, closed"
bill("B19", "2026-09-28", 2, 264000, written=True, days=30, pays=[("2026-12-24", "full")])
bill("B19", "2026-10-26", 1, 188000, written=True, days=30, pays=[("2026-12-24", "full")])

# Filler: older, settled invoices so the ledger looks like a real year of business
for b in ["B01", "B02", "B03", "B05", "B06", "B08", "B12"]:
    for _ in range(2):
        start = date(2026, 4, 1) + timedelta(days=rng.randint(0, 80))
        base = rng.randint(4, 60) * 10000
        on_time = rng.random() < 0.6
        pay_day = start + timedelta(days=rng.randint(20, 44) if on_time else rng.randint(30, 44))
        bill(b, start.isoformat(), rng.randint(1, 3), base, written=True, days=45, pays=[(pay_day.isoformat(), "full")])

HISTORY = {
    "messages": [
        # Kaveri: full ladder so far
        {"buyer_id": "B01", "step": 1, "sent_on": "2026-10-12", "channel": "email", "summary": "Friendly reminder for 2 invoices"},
        {"buyer_id": "B01", "step": 2, "sent_on": "2026-11-09", "channel": "email", "summary": "Firm reminder with statutory interest"},
        {"buyer_id": "B01", "step": 3, "sent_on": "2026-12-07", "channel": "email", "summary": "Tax-deduction note to finance team"},
        # Nilgiri: friendly sent
        {"buyer_id": "B02", "step": 1, "sent_on": "2026-11-30", "channel": "email", "summary": "Friendly reminder"},
        # Marina: firm reminder, then promise
        {"buyer_id": "B03", "step": 1, "sent_on": "2026-11-02", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B03", "step": 2, "sent_on": "2026-12-01", "channel": "email", "summary": "Firm reminder"},
        # Coimbatore: friendly + firm
        {"buyer_id": "B06", "step": 1, "sent_on": "2026-11-05", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B06", "step": 2, "sent_on": "2026-12-03", "channel": "email", "summary": "Firm reminder"},
        # Hosur: friendly 3 days ago
        {"buyer_id": "B08", "step": 1, "sent_on": "2026-12-25", "channel": "whatsapp", "summary": "Friendly reminder"},
        # Trichy: up to legal notice on 18 Dec
        {"buyer_id": "B10", "step": 1, "sent_on": "2026-09-01", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B10", "step": 2, "sent_on": "2026-10-01", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B10", "step": 3, "sent_on": "2026-11-03", "channel": "email", "summary": "Tax-deduction note"},
        {"buyer_id": "B10", "step": 4, "sent_on": "2026-12-18", "channel": "email", "summary": "Legal notice (s.15-17)"},
        # pipeline buyers (imported history before DuesPilot)
        {"buyer_id": "B13", "step": 1, "sent_on": "2026-11-25", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B14", "step": 1, "sent_on": "2026-10-20", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B14", "step": 2, "sent_on": "2026-11-24", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B16", "step": 1, "sent_on": "2026-08-25", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B16", "step": 2, "sent_on": "2026-09-28", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B16", "step": 3, "sent_on": "2026-11-02", "channel": "email", "summary": "Tax-deduction note"},
        {"buyer_id": "B17", "step": 1, "sent_on": "2026-07-28", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B17", "step": 2, "sent_on": "2026-08-27", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B17", "step": 3, "sent_on": "2026-09-29", "channel": "email", "summary": "Tax-deduction note"},
        {"buyer_id": "B17", "step": 4, "sent_on": "2026-11-25", "channel": "email", "summary": "Legal notice (s.15-17)"},
        {"buyer_id": "B18", "step": 1, "sent_on": "2026-06-30", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B18", "step": 2, "sent_on": "2026-07-30", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B18", "step": 3, "sent_on": "2026-08-31", "channel": "email", "summary": "Tax-deduction note"},
        {"buyer_id": "B18", "step": 4, "sent_on": "2026-10-26", "channel": "email", "summary": "Legal notice (s.15-17)"},
        {"buyer_id": "B19", "step": 1, "sent_on": "2026-11-23", "channel": "email", "summary": "Friendly reminder"},
        # Salem: legal notice 20 Nov
        {"buyer_id": "B11", "step": 1, "sent_on": "2026-08-10", "channel": "email", "summary": "Friendly reminder"},
        {"buyer_id": "B11", "step": 2, "sent_on": "2026-09-08", "channel": "email", "summary": "Firm reminder"},
        {"buyer_id": "B11", "step": 3, "sent_on": "2026-10-12", "channel": "email", "summary": "Tax-deduction note"},
        {"buyer_id": "B11", "step": 4, "sent_on": "2026-11-20", "channel": "email", "summary": "Legal notice (s.15-17)"},
    ],
    "replies": [
        {"buyer_id": "B03", "on": "2026-12-04", "kind": "promise", "promise_date": "2026-12-20",
         "text": "Payment run delayed due to stock audit. Will clear all dues by 20th Dec."},
        {"buyer_id": "B01", "on": "2026-11-12", "kind": "note", "text": "Ramesh: 'Approval pending with our MD, will update.'"},
        {"buyer_id": "B11", "on": "2026-11-28", "kind": "note", "text": "No response to legal notice; phone calls not answered."},
        {"buyer_id": "B02", "on": "2026-12-02", "kind": "note", "text": "Priya: 'Quarter-end rush, will prioritise in January.'"},
    ],
}


def main() -> None:
    (OUT / "business.json").write_text(json.dumps(BUSINESS, indent=2))
    parties = pd.DataFrame([{
        "Buyer ID": p[0], "Party's Name": p[1], "Contact Person": p[2], "Designation": p[3], "Segment": p[4],
        "City": p[5], "Email": f"{p[2].split()[0].lower()}@{p[1].split()[0].lower()}.example.in",
        "Finance Email": f"finance@{p[1].split()[0].lower()}.example.in",
        "Phone": f"+91 9{rng.randint(100000000, 999999999)}", "Relationship": p[6], "Company": "Y" if p[7] else "N",
    } for p in PARTIES])
    bdf = pd.DataFrame(bills).sort_values("Date")
    rdf = pd.DataFrame(receipts).sort_values("Date")
    path = OUT / "sri_lakshmi_ledger_dec2026.xlsx"
    with pd.ExcelWriter(path) as xw:
        bdf.to_excel(xw, sheet_name="Bills", index=False)
        rdf.to_excel(xw, sheet_name="Receipts", index=False)
        parties.to_excel(xw, sheet_name="Parties", index=False)
    (OUT / "history.json").write_text(json.dumps(HISTORY, indent=2))
    print(f"wrote {len(bdf)} bills, {len(rdf)} receipts, {len(parties)} parties -> {path.name}")


if __name__ == "__main__":
    main()
