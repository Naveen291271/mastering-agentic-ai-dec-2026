"""Source of truth for every citation: the exact official file, the exact page, and the cited passage highlighted.

PDF sources (MSMED Act) are rendered page by page with pypdfium2 and the cited text is highlighted on the page image.
Web sources (Income-tax Act page, RBI, PIB) are the saved official pages: their readable text, with the passage marked.
"""
from __future__ import annotations

import hashlib
import io
import re
from functools import lru_cache
from pathlib import Path

from duespilot import config as C
from duespilot.law.corpus import _html_text

RAW = C.LAW_DIR / "raw"
DOCS = {  # official URL -> saved file and how to show it
    "https://industries.delhi.gov.in/sites/default/files/Industries/generic_multiple_files/25_msmed_act_2006.pdf":
        {"file": "msmed_act_2006_delhi25.pdf", "title": "The Micro, Small and Medium Enterprises Development Act, 2006",
         "issuer": "Gazette of India (Act No. 27 of 2006) · copy hosted by Govt. of NCT of Delhi", "kind": "pdf", "short": "MSMED Act 2006"},
    "https://www.incometaxindia.gov.in/w/section-37-176":
        {"file": "ita2025_s37_a.html", "title": "Income-tax Act, 2025: Section 37 (deductions not allowed)",
         "issuer": "Income Tax Department, Government of India", "kind": "html", "short": "Income-tax Act 2025"},
    "https://www.rbi.org.in/scripts/FS_PressRelease.aspx?prid=64220":
        {"file": "rbi_policy_dec2026.html", "title": "RBI Monetary Policy Statement, December 2026",
         "issuer": "Reserve Bank of India", "kind": "html", "short": "RBI policy, Dec 2026"},
    "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12126&Mode=0":
        {"file": "rbi_circular_traders_2021.html", "title": "RBI circular: inclusion of retail and wholesale traders as MSMEs (2021)",
         "issuer": "Reserve Bank of India", "kind": "html", "short": "RBI circular 2021"},
    "https://www.rbi.org.in/scripts/FS_FAQs.aspx?Id=84":
        {"file": "rbi_msme_faq.html", "title": "RBI FAQs: Micro, Small and Medium Enterprises",
         "issuer": "Reserve Bank of India", "kind": "html", "short": "RBI MSME FAQs"},
    "https://pib.gov.in/PressReleasePage.aspx?PRID=2302977":
        {"file": "pib_odr_aug2026.html", "title": "PIB: MSME Online Dispute Resolution portal (Aug 2026)",
         "issuer": "Press Information Bureau, Government of India", "kind": "html", "short": "PIB release on MSME ODR"},
}
CACHE = C.RUNTIME_DIR / "source_pages"


def doc_for(url: str) -> dict | None:
    d = DOCS.get(url)
    if not d:
        return None
    path = RAW / d["file"]
    return {**d, "url": url, "path": path, "exists": path.exists()}


def _norm_map(text: str) -> tuple[str, list[int]]:
    """Lower-case alphanumerics with single spaces, plus a map from each normalised character back to the original index."""
    out, idx, space = [], [], True
    for i, ch in enumerate(text):
        if ch.isalnum():
            out.append(ch.lower())
            idx.append(i)
            space = False
        elif not space:
            out.append(" ")
            idx.append(i)
            space = True
    return "".join(out), idx


def _norm(s: str) -> str:
    return _norm_map(s)[0].strip()


def _find(hay_norm: str, passage: str) -> tuple[int, int] | None:
    """Locate a passage (its opening words) in normalised text; return the normalised span it covers."""
    span = _find_one(hay_norm, passage)
    if span is None and ": " in passage[:160]:  # some chunks carry a "Source title: " prefix
        span = _find_one(hay_norm, passage.split(": ", 1)[1])
    return span


def _find_one(hay_norm: str, passage: str) -> tuple[int, int] | None:
    p = _norm(passage)
    for n in (160, 90, 50, 30):
        probe = p[:n].strip()
        if len(probe) < 12:
            continue
        k = hay_norm.find(probe)
        if k >= 0:
            return k, min(len(hay_norm), k + len(p))
    return None


# ---------------- PDF ----------------
@lru_cache(maxsize=8)
def _pdf_pages(path: str) -> tuple[str, ...]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        return tuple(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    finally:
        pdf.close()


def page_count(url: str) -> int:
    d = doc_for(url)
    return len(_pdf_pages(str(d["path"]))) if d and d["kind"] == "pdf" else 1


def locate(url: str, passage: str) -> int | None:
    """1-based page of the official PDF where the cited passage starts."""
    d = doc_for(url)
    if not d or d["kind"] != "pdf" or not d["exists"]:
        return None
    for i, t in enumerate(_pdf_pages(str(d["path"]))):
        if _find(_norm_map(t)[0], passage):
            return i + 1
    return None


def render_page(url: str, page: int, passage: str | None = None, scale: float = 1.6) -> bytes:
    """The page as a JPEG, with the cited passage highlighted. Cached on disk."""
    d = doc_for(url)
    key = hashlib.sha256(f"{d['file']}|{page}|{passage or ''}|{scale}".encode()).hexdigest()[:16]
    out = CACHE / f"{key}.jpg"
    if out.exists():
        return out.read_bytes()
    frac_file = out.with_suffix(".pos")
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    pdf = pdfium.PdfDocument(str(d["path"]))
    try:
        pg = pdf[page - 1]
        img = pg.render(scale=scale).to_pil().convert("RGB")
        if passage:
            tp = pg.get_textpage()
            text = tp.get_text_range()
            norm, idx = _norm_map(text)
            span = _find(norm, passage)
            if span:
                a, b = idx[span[0]], idx[max(span[0], span[1] - 1)]
                height = pg.get_height()
                lines: dict[int, list[float]] = {}
                for i in range(a, b + 1):
                    try:
                        left, bottom, right, top = tp.get_charbox(i, loose=True)
                    except Exception:  # noqa: S112  (generated characters have no box)
                        continue
                    if right - left <= 0:
                        continue
                    k = round(top / 4)
                    box = lines.setdefault(k, [left, bottom, right, top])
                    box[0], box[1], box[2], box[3] = min(box[0], left), min(box[1], bottom), max(box[2], right), max(box[3], top)
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                dr = ImageDraw.Draw(overlay)
                for left, bottom, right, top in lines.values():
                    dr.rectangle([left * scale - 2, (height - top) * scale - 1, right * scale + 2, (height - bottom) * scale + 1],
                                 fill=(253, 224, 71, 105))
                xr = [v[2] for v in lines.values()]
                if xr:  # a bar in the right margin marks where the cited passage is
                    ys = [(height - v[3]) * scale for v in lines.values()] + [(height - v[1]) * scale for v in lines.values()]
                    x = img.size[0] - 12  # at the page edge, clear of the side notes
                    dr.rectangle([x, min(ys), x + 5, max(ys)], fill=(15, 118, 110, 230))
                img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
                if lines:
                    CACHE.mkdir(parents=True, exist_ok=True)
                    frac_file.write_text(f"{min((height - v[3]) for v in lines.values()) / height:.4f}")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82, optimize=True)
    finally:
        pdf.close()
    CACHE.mkdir(parents=True, exist_ok=True)
    out.write_bytes(buf.getvalue())
    return buf.getvalue()


def highlight_position(url: str, page: int, passage: str, scale: float = 1.6) -> float:
    """Where the highlighted passage starts on the page, as a fraction of the page height (0 = top)."""
    render_page(url, page, passage, scale)
    d = doc_for(url)
    key = hashlib.sha256(f"{d['file']}|{page}|{passage or ''}|{scale}".encode()).hexdigest()[:16]
    f = (CACHE / f"{key}.pos")
    return float(f.read_text()) if f.exists() else 0.0


# ---------------- web pages ----------------
@lru_cache(maxsize=8)
def html_text(url: str) -> str:
    d = doc_for(url)
    return re.sub(r"\s+", " ", _html_text(Path(d["path"]))).strip() if d and d["exists"] else ""


def html_excerpt(url: str, passage: str, context: int = 1600) -> tuple[str, str, str]:
    """(before, cited passage, after) from the saved official page, so the passage can be shown highlighted in context."""
    text = html_text(url)
    norm, idx = _norm_map(text)
    span = _find(norm, passage)
    if not span:
        return "", passage, ""
    a, b = idx[span[0]], idx[max(span[0], span[1] - 1)] + 1
    return text[max(0, a - context):a], text[a:b], text[b:b + context]
