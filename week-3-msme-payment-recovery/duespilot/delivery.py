"""Local delivery: approved messages are really delivered, to a local mailbox folder, not the internet.

Each delivery writes:
  runtime/mailbox/<date>_<buyer>_<step>.eml   a standard email file (opens in Apple Mail / Outlook / Thunderbird)
  runtime/mailbox/<date>_<buyer>_<step>.pdf   the same message as a printable letter on the business letterhead
The .eml carries the PDF as an attachment, exactly as a real send would. Swapping this for SMTP/WhatsApp later is one
function (`deliver`); everything upstream (approval, routing, tracking) stays the same.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

from fpdf import FPDF

from duespilot import config as C

MAILBOX = C.RUNTIME_DIR / "mailbox"
_UNICODE_FONT = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:40]


def _ascii(s: str) -> str:
    for a, b in (("₹", "Rs. "), ("—", "-"), ("–", "-"), ("•", "-"), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("…", "...")):
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


class _Letter(FPDF):
    footer_text = ""
    footer_font = "Helvetica"

    def footer(self) -> None:  # drawn inside the bottom margin on every page (never creates an extra page)
        self.set_y(-12)
        self.set_font(self.footer_font, "", 7.5)
        self.set_text_color(120, 120, 120)
        self.cell(0, 5, self.footer_text, align="C")


def letter_pdf(path: Path, profile: dict, to_name: str, to_org: str, subject: str, body: str, on: date) -> Path:
    pdf = _Letter()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()
    uni = _UNICODE_FONT.exists()
    if uni:
        pdf.add_font("U", "", str(_UNICODE_FONT))
    font = "U" if uni else "Helvetica"
    # Arial Unicode has no ₹ glyph, so letters print "Rs." (standard on printed Indian business letters)
    txt = (lambda s: s.replace("₹", "Rs. ")) if uni else _ascii
    pdf.footer_font = font
    pdf.footer_text = txt("Prepared with DuesPilot · demo with fictional data · delivered to a local mailbox, not sent over the internet")
    # letterhead
    pdf.set_fill_color(15, 118, 110)
    pdf.rect(0, 0, 210, 26, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(14, 6)
    pdf.set_font(font, "", 15)
    pdf.cell(0, 8, txt(profile["name"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(14)
    pdf.set_font(font, "", 8.5)
    pdf.cell(0, 5, txt(f"{profile.get('address', '')} · Udyam {profile['udyam_number']} · GSTIN {profile.get('gstin', '')}"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(30, 30, 30)
    pdf.set_xy(14, 34)
    # A formal notice already carries its own date/address block; only add ours to ordinary letters.
    has_own_block = bool(re.search(r"^\s*(date:|to,)", body[:500], re.I | re.M))
    if not has_own_block:
        pdf.set_font(font, "", 10)
        pdf.cell(0, 6, txt(f"Date: {on:%d %B %Y}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_x(14)
        pdf.cell(0, 6, txt(f"To: {to_name}, {to_org}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.set_x(14)
        pdf.set_font(font, "", 11)
        pdf.multi_cell(182, 6, txt(f"Subject: {subject}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    pdf.set_font(font, "", 10)
    for para in body.split("\n"):
        pdf.set_x(14)
        pdf.multi_cell(182, 5.2, txt(para) if para.strip() else " ", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))
    return path


def deliver(msg: dict, buyer: dict, profile: dict, on: date) -> dict:
    """Deliver one approved message to the local mailbox. Returns {'eml': path, 'pdf': path, 'message_id': ...}."""
    MAILBOX.mkdir(parents=True, exist_ok=True)
    stem = f"{on:%Y-%m-%d}_{buyer['buyer_id']}_{_safe(buyer['name'])}_step{msg['step']}_{msg['id'][:6]}"
    pdf_path = letter_pdf(MAILBOX / f"{stem}.pdf", profile, buyer["contact_name"], buyer["name"], msg["subject"], msg["body"], on)
    em = EmailMessage()
    em["From"] = f"{profile.get('owner_name') or profile['name']} <{profile.get('email') or 'accounts@example.in'}>"
    em["To"] = msg["to_addr"]
    em["Subject"] = msg["subject"]
    em["Date"] = format_datetime(datetime.combine(on, datetime.min.time()).astimezone())
    mid = make_msgid(domain="duespilot.local")
    em["Message-ID"] = mid
    em["X-DuesPilot-Step"] = str(msg["step"])
    em["X-DuesPilot-Note"] = "Demo: delivered to a local mailbox folder, not sent over the internet"
    em.set_content(msg["body"])
    em.add_attachment(pdf_path.read_bytes(), maintype="application", subtype="pdf", filename=pdf_path.name)
    eml_path = MAILBOX / f"{stem}.eml"
    eml_path.write_bytes(bytes(em))
    # stored relative to the runtime folder, so a saved demo snapshot works on any machine
    return {"eml": rel(eml_path), "pdf": rel(pdf_path), "message_id": mid}


def rel(p: Path | str) -> str:
    p = Path(p)
    try:
        return str(p.relative_to(C.RUNTIME_DIR))
    except ValueError:
        return str(p)


def resolve(p: str | None) -> Path | None:
    """Turn a stored path (relative to the runtime folder, or absolute) back into a real file path."""
    if not p:
        return None
    q = Path(p)
    q = (q if q.is_absolute() else C.RUNTIME_DIR / q).resolve()
    root = Path(C.RUNTIME_DIR).resolve()
    return q if q == root or root in q.parents else None  # never serve a file outside the runtime folder


def mailbox_files() -> list[Path]:
    return sorted(MAILBOX.glob("*.eml"), reverse=True) if MAILBOX.exists() else []
