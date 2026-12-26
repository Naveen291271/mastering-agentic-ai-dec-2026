"""Build the law corpus: official texts -> clean, citable chunks (one chunk = one section or clause).

Sources (all public, government-hosted):
- MSMED Act 2006 (Gazette copy hosted by Delhi Industries Dept)      -> sections 2, 15-24
- Income-tax Act 2025, s.37 (incometaxindia.gov.in)                  -> s.37(2)(g) and (3)
- RBI Monetary Policy Statement, 4 Dec 2026 (rbi.org.in)             -> current Bank Rate
- RBI circular 7 Jul 2021 quoting MSME OM 2 Jul 2021 (rbi.org.in)    -> traders: priority-sector lending only
- RBI FAQ on MSMEs (rbi.org.in)                                      -> delayed-payment Q&A
- PIB release 25 Aug 2026, Ministry of MSME (pib.gov.in)             -> Facilitation Councils, conciliation, ODR
"""
from __future__ import annotations

import html
import json
import re

from pypdf import PdfReader

from duespilot import config as C

RAW = C.LAW_DIR / "raw"
OUT = C.LAW_DIR / "chunks.json"

SOURCES = {
    "msmed": ("MSMED Act 2006", "https://industries.delhi.gov.in/sites/default/files/Industries/generic_multiple_files/25_msmed_act_2006.pdf"),
    "ita2025": ("Income-tax Act 2025", "https://www.incometaxindia.gov.in/w/section-37-176"),
    "rbi_policy": ("RBI Monetary Policy Statement, 4 Dec 2026", "https://www.rbi.org.in/scripts/FS_PressRelease.aspx?prid=64220"),
    "rbi_traders": ("RBI circular, 7 Jul 2021 (MSME OM 2 Jul 2021 on traders)", "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12126&Mode=0"),
    "rbi_faq": ("RBI FAQs on MSMEs", "https://www.rbi.org.in/scripts/FS_FAQs.aspx?Id=84"),
    "pib_odr": ("PIB, Ministry of MSME, 25 Aug 2026", "https://pib.gov.in/PressReleasePage.aspx?PRID=2302977"),
}

MSMED_TITLES = {
    "2": "Definitions", "15": "Liability of buyer to make payment", "16": "Date from which and rate at which interest is payable",
    "17": "Recovery of amount due", "18": "Reference to Micro and Small Enterprises Facilitation Council",
    "19": "Application for setting aside decree, award or order", "20": "Establishment of Micro and Small Enterprises Facilitation Council",
    "21": "Composition of Micro and Small Enterprises Facilitation Council", "22": "Requirement to specify unpaid amount with interest in the annual statement of accounts",
    "23": "Interest not to be allowed as deduction from income", "24": "Overriding effect",
}


def _html_text(path) -> str:
    s = path.read_text(errors="ignore")
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).strip()


def _clean_pdf(t: str) -> str:
    t = re.sub(r"zyxwvutsrqponmlkjihgfedcbaZYXWVUTSRQPONMLKJIHGFEDCBA", "", t)
    t = t.replace("d2Y", "day").replace("'as the case may be;", "as the case may be,")
    t = re.sub(r"THE GAZETTE OF INDIA EXTRAORDINARY \[PART [^\n]*", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t


def _words(s: str) -> int:
    return len(s.split())


def msmed_chunks() -> list[dict]:
    pdf = PdfReader(str(RAW / "msmed_act_2006_delhi25.pdf"))
    t = _clean_pdf("\n".join(p.extract_text() or "" for p in pdf.pages))
    # Section starts appear as "\n<n>. " in increasing order; walk them in sequence to avoid false matches.
    starts, pos = {}, 0
    for n in range(1, 31):
        m = re.search(rf"\n{n}\.\s", t[pos:])
        if m:
            starts[n] = pos + m.start()
            pos = starts[n] + 1
    order = sorted(starts.items(), key=lambda kv: kv[1])
    sections = {}
    for i, (n, s) in enumerate(order):
        e = order[i + 1][1] if i + 1 < len(order) else len(t)
        sections[str(n)] = re.sub(r"\s+", " ", t[s:e]).strip()
    title, url = SOURCES["msmed"]
    chunks = []
    # Section 2: split into lettered clauses; keep the ones about buyers, suppliers, acceptance, enterprises.
    s2 = sections.get("2", "")
    # Walk clauses (a), (b), (c)... in alphabetical order so roman sub-items like (i) "the day of
    # acceptance" inside clause (b)'s Explanation are not mistaken for clause (i).
    pos, found = 0, []
    for letter in "abcdefghijklmnop":
        m = re.search(rf"\({letter}\)\s\"", s2[pos:])
        if m:
            found.append((letter, pos + m.start()))
            pos = pos + m.start() + 1
    for i, (clause, s) in enumerate(found):
        e = found[i + 1][1] if i + 1 < len(found) else len(s2)
        p = s2[s:e].strip()
        if clause in {"b", "d", "e", "f", "g", "h", "m", "n"}:
            chunks.append({"id": f"msmed-s2-{clause}", "doc": "msmed", "title": title, "url": url,
                           "cite": f"MSMED Act 2006, s.2({clause})", "heading": "Definitions", "text": p[:2400]})
    for n in range(15, 25):
        body = sections.get(str(n))
        if not body:
            continue
        # strip trailing marginal notes / next chapter headings
        body = re.split(r"\sCHAPTER\s?[VI]+\b", body)[0]
        heading = MSMED_TITLES.get(str(n), "")
        sub = re.split(r"\s(?=\(\d\)\s)", body) if _words(body) > 320 else [body]
        for k, piece in enumerate(sub):
            m = re.match(r"\((\d)\)", piece)
            cite = f"MSMED Act 2006, s.{n}" + (f"({m.group(1)})" if m else "")
            if k == 0 and not m and len(sub) > 1:
                cite = f"MSMED Act 2006, s.{n}"
            chunks.append({"id": f"msmed-s{n}-{k}", "doc": "msmed", "title": title, "url": url, "cite": cite,
                           "heading": heading, "text": piece})
    return chunks


def ita_chunks() -> list[dict]:
    s = _html_text(RAW / "ita2025_s37_a.html")
    i = s.find("Certain deductions allowed on actual payment")
    j = s.find("(4) If interest on loans", i)
    body = s[i:j if j > 0 else i + 4000]
    title, url = SOURCES["ita2025"]
    g_start = body.find("( g ) amount payable by the assessee to a micro or small enterprise")
    out = [{"id": "ita2025-s37-2", "doc": "ita2025", "title": title, "url": url, "cite": "Income-tax Act 2025, s.37(2)",
            "heading": "Certain deductions allowed on actual payment basis only", "text": body[: max(g_start, 0) + 260]}]
    s3 = body.find("(3) In case the amounts specified")
    if s3 > 0:
        out.append({"id": "ita2025-s37-3", "doc": "ita2025", "title": title, "url": url, "cite": "Income-tax Act 2025, s.37(2)(g) and (3)",
                    "heading": "MSE payments: deduction only in the year actually paid",
                    "text": body[g_start:g_start + 260] + " " + body[s3:]})
    return out


def rbi_policy_chunks() -> list[dict]:
    s = _html_text(RAW / "rbi_policy_dec2026.html")
    i = s.find("the MPC voted to increase the policy repo rate")
    title, url = SOURCES["rbi_policy"]
    return [{"id": "rbi-policy-2026-12-04", "doc": "rbi_policy", "title": title, "url": url,
             "cite": "RBI Monetary Policy Statement, 4 Dec 2026", "heading": "Bank Rate",
             "text": "Reserve Bank of India, Monetary Policy Statement, 4 December 2026: " + s[max(0, i - 200): i + 500]}]


def rbi_traders_chunks() -> list[dict]:
    s = _html_text(RAW / "rbi_circular_traders_2021.html")
    i = s.find("Ministry of Micro, Small and Medium Enterprises vide Office Memorandum")
    title, url = SOURCES["rbi_traders"]
    return [{"id": "rbi-traders-2021", "doc": "rbi_traders", "title": title, "url": url,
             "cite": "RBI circular 7 Jul 2021 / MSME OM 2 Jul 2021", "heading": "Retail and wholesale traders",
             "text": s[max(0, i - 300): i + 900]}]


def rbi_faq_chunks() -> list[dict]:
    s = _html_text(RAW / "rbi_msme_faq.html")
    title, url = SOURCES["rbi_faq"]
    out = []
    i = s.find("Medium Enterprises Development (MSMED), Act 2006, for the goods and services supplied")
    if i > 0:
        out.append({"id": "rbi-faq-delayed-payment", "doc": "rbi_faq", "title": title, "url": url,
                    "cite": "RBI FAQs on MSMEs (delayed payments)", "heading": "Delayed payments to MSMEs",
                    "text": s[max(0, i - 250): i + 1400]})
    return out


def pib_chunks() -> list[dict]:
    s = _html_text(RAW / "pib_odr_aug2026.html")
    i = s.find("Parishrama Adalat")
    title, url = SOURCES["pib_odr"]
    body = s[i:i + 6000]
    paras = [body[k:k + 1600] for k in range(0, min(len(body), 4800), 1600)]
    return [{"id": f"pib-odr-2026-{k}", "doc": "pib_odr", "title": title, "url": url,
             "cite": "PIB (Ministry of MSME), 25 Aug 2026", "heading": "Delayed-payment dispute resolution (conciliation, ODR)",
             "text": p} for k, p in enumerate(paras)]


def build() -> list[dict]:
    chunks = msmed_chunks() + ita_chunks() + rbi_policy_chunks() + rbi_traders_chunks() + rbi_faq_chunks() + pib_chunks()
    for c in chunks:
        c["text"] = re.sub(r"\s+", " ", c["text"]).strip()
        c["words"] = _words(c["text"])
    OUT.write_text(json.dumps(chunks, indent=1, ensure_ascii=False))
    return chunks


if __name__ == "__main__":
    cs = build()
    print(f"{len(cs)} chunks -> {OUT.relative_to(C.ROOT)}")
    for c in cs:
        print(f"  {c['cite']:<45} {c['words']:>4}w  {c['text'][:70]!r}")
