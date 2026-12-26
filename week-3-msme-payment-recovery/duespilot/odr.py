"""ODR reference pack: everything the owner needs to file a delayed-payment case on the MSME ODR portal
(odr.msme.gov.in), reference under MSMED Act s.18. Generated as PDF + Markdown, marked DRAFT for CA review.

Contents: 1 case summary, 2 parties, 3 invoice schedule, 4 interest computation (month by month),
5 draft statement of claim, 6 document checklist, 7 communication history.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fpdf import FPDF

from duespilot import config as C
from duespilot import store
from duespilot.money import inr

PACK_DIR = C.RUNTIME_DIR / "odr_packs"


def _rs(s: str) -> str:
    for a, b in (("₹", "Rs. "), ("—", "-"), ("–", "-"), ("•", "-"), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("…", "...")):
        s = s.replace(a, b)
    return s


def pack_markdown(case_id: str, f: dict, prof: dict) -> str:
    b = f["buyer"]
    as_of = date.fromisoformat(f["as_of"])
    lines = [
        "# DRAFT: MSME ODR reference pack", "",
        "> Prepared by DuesPilot. **Review with your CA or advocate before filing on odr.msme.gov.in.** Not legal advice.", "",
        "## 1. Case summary",
        f"- Claimant (supplier): **{prof['name']}**, Udyam {prof['udyam_number']} ({prof['category']} enterprise, {prof['activity']}), "
        f"{prof.get('address', '')}",
        f"- Respondent (buyer): **{b['name']}**, {b['city']}, contact {b['contact_name']} ({b['contact_role']}), {b['email']}",
        f"- Amount claimed as of {as_of:%d %b %Y}: principal **{inr(f['principal_overdue'])}** + statutory interest "
        f"**{inr(f['interest_due'])}** = **{inr(f['total_claim'])}** (MSMED Act 2006, s.16-17); interest continues until payment.",
        "- Forum: Micro and Small Enterprises Facilitation Council, reference under MSMED Act 2006, s.18 (via the MSME ODR portal).", "",
        "## 2. Invoice schedule", "",
        "| Invoice | Date | Delivered | Accepted | Due | Days late | Outstanding | Interest |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i in f["chase"]:
        lines.append(f"| {i['invoice_no']} | {i['invoice_date']} | {i['delivery_date']} | {i['acceptance_date']} | {i['due_date']} | "
                     f"{i['days_overdue']} | {inr(i['outstanding'], paise=True)} | {inr(i['interest'], paise=True)} |")
    lines += ["", "## 3. Interest computation (compound, monthly rests, 3 x RBI Bank Rate)", ""]
    for i in f["chase"]:
        lines += [f"**{i['invoice_no']}**: {i['interest_note']}", "", "| From | To (excl.) | Days | Base | Rate p.a. | Interest |", "|---|---|---|---|---|---|"]
        lines += [f"| {p['from']} | {p['to']} | {p['days']} | {inr(p['base'], paise=True)} | {p['rate_pct']}% | {inr(p['interest'], paise=True)} |"
                  for p in i["interest_periods"]]
        lines.append("")
    lines += [
        "## 4. Draft statement of claim",
        f"1. The claimant is a {prof['category']} enterprise registered under Udyam number {prof['udyam_number']} and a 'supplier' "
        "within the meaning of MSMED Act 2006, s.2(n). The supplies listed above were made after the date of registration.",
        "2. The respondent accepted the goods; where no written objection was raised within 15 days of delivery, acceptance is deemed "
        "on the delivery date (MSMED Act 2006, s.2(b)).",
        "3. Payment was due within the agreed period, not exceeding 45 days from acceptance, or within 15 days where there was no "
        "written agreement (MSMED Act 2006, s.15). The respondent has failed to pay.",
        "4. The respondent is liable to pay compound interest with monthly rests at three times the Bank Rate notified by the "
        "Reserve Bank of India (MSMED Act 2006, s.16) together with the principal (MSMED Act 2006, s.17).",
        f"5. A legal notice was issued on {f['last_step_on']}; the 15-day period has expired without payment.",
        f"6. The claimant prays that the Council direct the respondent to pay {inr(f['total_claim'])} with further interest until "
        "realisation, and costs.", "",
        "## 5. Document checklist",
        "- [ ] Udyam Registration Certificate", "- [ ] Purchase orders / contracts (written agreement on credit period, if any)",
        "- [ ] Tax invoices and e-way bills", "- [ ] Delivery challans / proof of delivery (with dates)",
        "- [ ] Ledger statement for the respondent", "- [ ] Correspondence: reminders, legal notice and proof of dispatch",
        "- [ ] Bank statement showing part payments (if any)", "",
        "## 6. Communication history",
    ]
    events = [(m["sent_on"], f"we sent step {m['step']} ({m['status'].replace('_', ' ')}): {m['subject'] or ''}")
              for m in store.messages(b["buyer_id"])]
    events += [(r["on_date"], f"buyer {r['kind']}: {r['text']}") for r in store.replies(b["buyer_id"])]
    lines += [f"- {when}: {what}" for when, what in sorted(events)]
    return "\n".join(lines)


def build_pack(case_id: str, f: dict, prof: dict) -> Path:
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    md = pack_markdown(case_id, f, prof)
    base = PACK_DIR / f"ODR_pack_{f['buyer']['buyer_id']}_{f['as_of']}"
    base.with_suffix(".md").write_text(md)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()
    for raw in md.splitlines():
        line = _rs(raw).replace("**", "").replace("> ", "")
        line = line.encode("latin-1", "replace").decode("latin-1")
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 15)
            pdf.multi_cell(0, 8, line[2:], new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(0, 7, line[3:], new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("|---"):
            continue
        elif line.startswith("|"):
            pdf.set_font("Courier", "", 7)
            pdf.multi_cell(0, 4, "  ".join(c.strip() for c in line.strip("|").split("|")), new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 9.5)
            pdf.multi_cell(0, 5, line or " ", new_x="LMARGIN", new_y="NEXT")
    out = base.with_suffix(".pdf")
    pdf.output(str(out))
    return out
