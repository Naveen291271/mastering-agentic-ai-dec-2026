"""Safe, deterministic message templates for every ladder step.

Used (1) when no AI model is available (offline / budget reached / all models failed), (2) when an AI draft
fails the critic twice, and (3) in tests. They pass the critic by construction.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from duespilot import config as C
from duespilot.ladder import Step
from duespilot.money import inr

REQUIRED_CITES = {
    Step.FRIENDLY: [],
    Step.FIRM: ["MSMED Act 2006, s.15", "MSMED Act 2006, s.16"],
    Step.TAX_NOTE: ["Income-tax Act 2025, s.37(2)(g)", "MSMED Act 2006, s.16", "MSMED Act 2006, s.23"],
    Step.LEGAL_NOTICE: ["MSMED Act 2006, s.15", "MSMED Act 2006, s.16", "MSMED Act 2006, s.17", "MSMED Act 2006, s.18"],
    Step.ODR: ["MSMED Act 2006, s.17", "MSMED Act 2006, s.18"],
}


def invoice_lines(f: dict, with_interest: bool) -> str:
    lines = []
    for inv in f["chase"]:
        due = date.fromisoformat(inv["due_date"]).strftime("%d %b %Y") if inv["due_date"] else "-"
        head = f"- {inv['invoice_no']} dated {date.fromisoformat(inv['invoice_date']):%d %b %Y}"
        if inv["status"] == "paid_late":
            if not with_interest:
                continue  # nothing to ask for in a reminder that does not mention interest
            paid = date.fromisoformat(inv["last_paid_on"]).strftime("%d %b %Y") if inv.get("last_paid_on") else "later"
            lines.append(f"{head}: paid on {paid}, {inv['days_overdue']} days after the due date ({due}); statutory interest {inr(inv['interest'])}")
            continue
        s = f"{head}: {inr(inv['outstanding'])} outstanding (due {due})"
        if with_interest and inv["covered"]:
            s += f"; statutory interest to date {inr(inv['interest'])}"
        lines.append(s)
    return "\n".join(lines)


def waiver_deadline(as_of: date) -> date:
    return as_of + timedelta(days=C.WAIVER_WINDOW_DAYS)


def render(step: Step, f: dict, profile: dict, offer_waiver: bool = False) -> tuple[str, str]:
    """Return (subject, body) for a step."""
    b = f["buyer"]
    as_of = date.fromisoformat(f["as_of"])
    owner, biz = profile.get("owner_name") or "Accounts Team", profile["name"]
    sign = f"Warm regards,\n{owner}\n{biz}\nUdyam: {profile['udyam_number']} | {profile.get('phone', '')}"
    principal, interest, total = f["principal_overdue"], f["interest_due"], f["total_claim"]
    covered = f["covered_unpaid"] or f["interest_only"]
    dl = waiver_deadline(as_of).strftime("%d %b %Y")
    waiver = (f"\n\nIf the outstanding amount of {inr(principal)} reaches us by {dl}, we will be happy to waive "
              f"the statutory interest of {inr(interest)}.") if offer_waiver and covered and Decimal(principal) > 0 and step in (Step.FIRM, Step.TAX_NOTE) else ""

    if step == Step.FRIENDLY:
        subj = f"Gentle reminder: payment due for {len(f['chase'])} invoice(s) - {biz}"
        body = (f"Dear {b['contact_name']},\n\nGreetings from {biz}. We hope all is well at {b['name']}.\n\n"
                f"This is a gentle reminder that the following invoice(s) are past their due date:\n{invoice_lines(f, False)}\n\n"
                f"Total outstanding: {inr(principal)}.\n\nCould you please let us know the expected payment date? "
                f"If the payment has already been processed, kindly share the UTR so we can update our records.\n\n{sign}")
        return subj, body

    if step == Step.FIRM:
        if f["interest_only"] and Decimal(principal) == 0:
            subj = f"Statutory interest for delayed payment: {inr(interest)} - {biz}"
            body = (f"Dear {b['contact_name']},\n\nThank you for clearing our invoices. Some payments, however, reached us after "
                    f"their due dates:\n{invoice_lines(f, True)}\n\nAs a registered small enterprise (Udyam "
                    f"{profile['udyam_number']}), payments to us are due within the period in section 15 of the MSMED Act 2006 "
                    f"(MSMED Act 2006, s.15). Under section 16 (MSMED Act 2006, s.16), delayed payments carry compound interest "
                    f"with monthly rests at three times the RBI Bank Rate. The interest on the above works out to {inr(interest)}.\n\n"
                    f"We request you to remit this amount, or let us know a convenient date. We would also appreciate payments "
                    f"within the due date going forward.\n\n{sign}")
            return subj, body
        if covered:
            subj = f"Payment overdue: {inr(principal)} outstanding with statutory interest - {biz}"
            body = (f"Dear {b['contact_name']},\n\nDespite our earlier reminder, the following invoice(s) remain unpaid:\n"
                    f"{invoice_lines(f, True)}\n\nTotal outstanding: {inr(principal)}. As a registered small enterprise "
                    f"(Udyam {profile['udyam_number']}), payments to us are due within the period in section 15 of the "
                    f"MSMED Act 2006 (MSMED Act 2006, s.15). Under section 16 (MSMED Act 2006, s.16), delayed payments carry "
                    f"compound interest with monthly rests at three times the RBI Bank Rate; this amounts to {inr(interest)} as of "
                    f"{as_of:%d %b %Y}.{waiver}\n\nWe value our relationship and request you to clear the dues at the earliest. "
                    f"Please confirm the payment date by return email.\n\n{sign}")
        else:
            subj = f"Payment overdue: {inr(principal)} outstanding - {biz}"
            body = (f"Dear {b['contact_name']},\n\nDespite our earlier reminder, the following invoice(s) remain unpaid:\n"
                    f"{invoice_lines(f, False)}\n\nTotal outstanding: {inr(principal)}. We request you to clear these dues "
                    f"within the next 7 days and confirm the payment date by return email.\n\n{sign}")
        return subj, body

    if step == Step.TAX_NOTE:
        subj = f"Unpaid dues to a registered small enterprise: tax deduction impact - {b['name']}"
        body = (f"Dear Finance Team,\n\nWe write regarding {inr(principal)} outstanding from {b['name']} to {biz}, a registered "
                f"small enterprise (Udyam {profile['udyam_number']}):\n{invoice_lines(f, True)}\n\n"
                f"For your tax planning, please note that under the Income-tax Act 2025 (Income-tax Act 2025, s.37(2)(g)), "
                f"an amount payable to a micro or small enterprise beyond the time limit in section 15 of the MSMED Act is "
                f"allowed as a deduction only in the tax year in which it is actually paid. Statutory interest under the MSMED "
                f"Act (MSMED Act 2006, s.16) of {inr(interest)} has also accrued, and such interest is not deductible for "
                f"income-tax purposes (MSMED Act 2006, s.23).{waiver}\n\nWe would appreciate your help in releasing the payment. "
                f"Please share the expected payment date.\n\n{sign}")
        return subj, body

    if step == Step.LEGAL_NOTICE:
        subj = f"DRAFT - Notice for payment under the MSMED Act 2006 - {b['name']}"
        body = (f"DRAFT - review with your advocate or CA before sending.\n\nTo,\n{b['contact_name']}, {b['contact_role']}\n"
                f"{b['name']}, {b['city']}\n\nSubject: Notice for payment of {inr(total)} under sections 15 to 18 of the MSMED Act 2006\n\n"
                f"1. {biz} (Udyam {profile['udyam_number']}) supplied goods to you under the invoices below, which were accepted:\n"
                f"{invoice_lines(f, True)}\n\n2. Under section 15 (MSMED Act 2006, s.15), payment was due within the agreed period, "
                f"not exceeding 45 days from acceptance. The amounts remain unpaid despite our reminders.\n\n"
                f"3. Under sections 16 and 17 (MSMED Act 2006, s.16; MSMED Act 2006, s.17), you are liable to pay the amount with "
                f"compound interest at three times the RBI Bank Rate with monthly rests: principal {inr(principal)} plus interest "
                f"{inr(interest)} as of {as_of:%d %b %Y}, a total of {inr(total)}, with interest continuing until payment.\n\n"
                f"4. Please pay {inr(total)} within 15 days of this notice. Failing this, we will make a reference to the Micro and "
                f"Small Enterprises Facilitation Council under section 18 (MSMED Act 2006, s.18) through the MSME ODR portal.\n\n"
                f"This notice is issued without prejudice to our other rights and remedies.\n\n{sign}")
        return subj, body

    if step == Step.ODR:
        subj = f"ODR reference pack ready: {b['name']} - {inr(total)}"
        body = (f"Reference pack for the MSME ODR portal (odr.msme.gov.in) against {b['name']}.\n\n"
                f"Amount claimed: principal {inr(principal)} plus statutory interest {inr(interest)} = {inr(total)} as of "
                f"{as_of:%d %b %Y} (MSMED Act 2006, s.17). Reference to the Micro and Small Enterprises Facilitation Council "
                f"under section 18 (MSMED Act 2006, s.18).\n\nInvoices:\n{invoice_lines(f, True)}\n\n"
                f"The legal notice was sent on {date.fromisoformat(f['last_step_on']):%d %b %Y} and the 15-day period has passed "
                f"without payment. Download the pack (case summary, invoice schedule, interest computation, draft statement of "
                f"claim, document checklist), review it with your CA, and file it on the portal.")
        return subj, body
    raise ValueError(f"No template for {step}")
