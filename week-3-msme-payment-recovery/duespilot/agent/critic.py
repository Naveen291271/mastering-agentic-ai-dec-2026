"""Code critic: checks every draft before the owner sees it. Deterministic, free, explainable.

Checks
1. Numbers: every ₹ amount in the draft must be one the calculator produced (no invented figures).
2. Citations: every section mentioned must be in the allowed set for this step (no invented law).
3. Invoices: every invoice number mentioned must belong to this buyer's case.
4. Required content per step (e.g. a firm reminder must state the interest amount).
5. Tone guardrails: no threats beyond the step (no "court", "police", "blacklist"...; no legal language in
   a friendly reminder; no statutory claims at all when the invoices are not covered by the MSMED Act).
6. Length limits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from duespilot.agent.templates import REQUIRED_CITES, waiver_deadline
from duespilot.ladder import Step
from duespilot.money import inr

AMOUNT_RE = re.compile(r"(?:₹|Rs\.?|INR)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)")
SECTION_RE = re.compile(r"(?:\bs\.|\bsection|\bsec\.)\s?(\d{1,3}[A-Z]?)(\(\d+\))?(\([a-z]\))?", re.I)
INVOICE_RE = re.compile(r"\bSLP/\d{2}-\d{2}/\d{4}\b")
ALWAYS_FORBIDDEN = ["police", "criminal", "jail", "arrest", "blacklist", "defame", "social media", "fir ", "cheating case"]
WAIVER_STEPS = (Step.FIRM, Step.TAX_NOTE)  # an interest-waiver offer only makes sense here
MAX_WORDS = {Step.FRIENDLY: 220, Step.FIRM: 320, Step.TAX_NOTE: 340, Step.LEGAL_NOTICE: 520, Step.ODR: 360}


@dataclass
class CriticResult:
    passed: bool
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def allowed_amounts(f: dict) -> set[Decimal]:
    vals = {f["principal_overdue"], f["interest_due"], f["total_claim"]}
    for inv in f["chase"] + f["disputed"]:
        vals |= {inv["amount"], inv["outstanding"], inv["interest"], inv["paid"], inv["credit_note"],
                 str(Decimal(inv["outstanding"]) + Decimal(inv["interest"]))}
    out = set()
    for v in vals:
        d = Decimal(v)
        out |= {d.quantize(Decimal("0.01")), d.quantize(Decimal("1"))}
    return out


def _norm_amount(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


def allowed_section_numbers(step: Step) -> set[str]:
    nums = set()
    for c in REQUIRED_CITES.get(step, []):
        m = re.search(r"s\.(\d+)", c)
        if m:
            nums.add(m.group(1))
    if step >= Step.FIRM:
        nums |= {"15", "16"}
    if step >= Step.LEGAL_NOTICE:
        nums |= {"17", "18"}
    return nums


def check(step: Step, subject: str, body: str, f: dict, offer_waiver: bool = False) -> CriticResult:
    issues: list[str] = []
    warnings: list[str] = []
    text = f"{subject}\n{body}"
    low = text.lower()
    covered = f["covered_unpaid"] or f["interest_only"]

    # 1. amounts
    ok_amounts = allowed_amounts(f)
    for m in AMOUNT_RE.finditer(text):
        try:
            v = _norm_amount(m.group(1))
        except Exception:
            issues.append(f"Unreadable amount '{m.group(0)}'.")
            continue
        if v.quantize(Decimal("0.01")) not in ok_amounts and v.quantize(Decimal("1")) not in ok_amounts:
            issues.append(f"Amount {m.group(0)} does not match any calculated figure.")

    # 2. citations
    allowed_secs = allowed_section_numbers(step)
    for m in SECTION_RE.finditer(text):
        num = m.group(1)
        ctx = text[max(0, m.start() - 60): m.end() + 40]
        if num == "37" and "37(2)(g)" in ctx.replace(" ", "") and step >= Step.TAX_NOTE:
            continue
        if num == "23" and step == Step.TAX_NOTE:
            continue
        if num not in allowed_secs:
            issues.append(f"Cites section {num}{m.group(2) or ''}, which is not allowed for this step.")

    # 3. invoice numbers
    case_invoices = {i["invoice_no"] for i in f["chase"] + f["disputed"] + f["not_due"]}
    for m in INVOICE_RE.finditer(text):
        if m.group(0) not in case_invoices:
            issues.append(f"Mentions invoice {m.group(0)}, which is not part of this case.")
    for inv in f["disputed"]:
        if inv["invoice_no"] in body and "dispute" not in low:
            issues.append(f"Disputed invoice {inv['invoice_no']} must not be chased.")

    # 4. required content
    if inr(f["principal_overdue"]) not in text and Decimal(f["principal_overdue"]) > 0:
        issues.append(f"Must state the total outstanding ({inr(f['principal_overdue'])}).")
    if step >= Step.FIRM and covered and inr(f["interest_due"]) not in text:
        issues.append(f"Must state the statutory interest ({inr(f['interest_due'])}).")
    if step == Step.TAX_NOTE and "37(2)(g)" not in text.replace(" ", ""):
        issues.append("Tax note must cite Income-tax Act 2025 s.37(2)(g).")
    if step == Step.LEGAL_NOTICE:
        if not body.strip().upper().startswith("DRAFT"):
            issues.append("Legal notice must start with 'DRAFT - review with your advocate or CA'.")
        if "15 days" not in low:
            issues.append("Legal notice must give 15 days to pay.")
        if "section 18" not in low and "s.18" not in low:
            issues.append("Legal notice must mention the section 18 reference.")
    if offer_waiver and step in WAIVER_STEPS and covered and Decimal(f["principal_overdue"]) > 0:
        if "waive" not in low:
            issues.append("The interest-waiver offer is missing.")
        dl = waiver_deadline(__import__("datetime").date.fromisoformat(f["as_of"])).strftime("%d %b %Y")
        if dl not in text:
            warnings.append(f"Waiver deadline should be {dl}.")

    # 5. tone
    for w in ALWAYS_FORBIDDEN:
        if w in low:
            issues.append(f"Forbidden/threatening wording: '{w.strip()}'.")
    if step <= Step.FIRM and any(w in low for w in ("court", "legal action", "legal notice", "lawyer", "advocate", "arbitration", "facilitation council")):
        issues.append("Too aggressive for this step: no legal-action language before the legal-notice step.")
    if step == Step.FRIENDLY and Decimal(f["principal_overdue"]) == 0:
        issues.append("Nothing is outstanding: a friendly reminder has nothing to ask for.")
    if step == Step.FRIENDLY and ("msmed" in low or "interest" in low):
        issues.append("A friendly reminder should not mention statutory interest or the MSMED Act.")
    if not covered and any(w in low for w in ("msmed", "statutory interest", "37(2)(g)", "facilitation council")):
        issues.append("These invoices are not covered by the MSMED Act: no statutory claims allowed.")

    # 6. length
    words = len(body.split())
    if words > MAX_WORDS.get(step, 400):
        issues.append(f"Too long ({words} words; limit {MAX_WORDS[step]}).")
    if words < 40:
        issues.append("Too short to be a complete message.")
    if not subject.strip():
        issues.append("Subject line is empty.")
    return CriticResult(not issues, issues, warnings)
