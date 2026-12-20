"""Step 2: clean raw Markdown into consistent, structure-preserving text.

Every heading style found in the corpus becomes an ATX heading (`#`, `##`, `###`) so
structure-aware chunkers can see sections:
  * setext headings (text underlined with === or ---)
  * bold-only lines   (**4. Additional provisions**)
  * numbered title lines (1. The Netflix Service)
Links keep their text, images/anchors/escapes/HTML entities are removed.

The cleaned files are frozen: golden-set evidence spans are character offsets into them.
Run: uv run python -m fpd.clean
"""
from __future__ import annotations

import html
import json
import re

from fpd import config as C

JUNK_LINES = {"copy link", "skip to main content", "print", "back to top", "table of contents", "jump to section"}

RE_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
RE_EMPTY_LINK = re.compile(r"\[\s*\]\([^)]*\)")
RE_LINK = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)")
RE_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")
RE_SETEXT = re.compile(r"^\s*(=+|-+)\s*$")
RE_BOLD_LINE = re.compile(r"^\s*(?:\*\*|__)(.{2,140}?)(?:\*\*|__)\s*:?\s*$")
RE_NUM_TITLE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})*\.?)\s+([A-Z][^\n]{1,90})$")
RE_HRULE = re.compile(r"^\s*([-*_]\s*){3,}$")
RE_ATX = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def _is_title_like(text: str) -> bool:
    t = text.strip()
    return 0 < len(t.split()) <= 14 and not t.endswith((".", ",", ";")) and len(t) <= 120


def clean_markdown(raw: str) -> str:
    text = html.unescape(raw).replace(" ", " ").replace("\r\n", "\n")
    text = RE_IMAGE.sub("", text)
    text = RE_EMPTY_LINK.sub("", text)
    text = RE_LINK.sub(r"\1", text)
    text = RE_ESCAPE.sub(r"\1", text)

    lines = [ln.rstrip() for ln in text.split("\n")]
    out: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if stripped.lower() in JUNK_LINES:
            continue
        m = RE_SETEXT.match(ln)
        if m and out and out[-1].strip() and not out[-1].lstrip().startswith(("#", "*", "-", "|")):
            level = "#" if m.group(1).startswith("=") else "##"
            out[-1] = f"{level} {out[-1].strip()}"
            continue
        if RE_HRULE.match(ln):
            continue
        if (m := RE_ATX.match(stripped)):
            title = m.group(2).replace("**", "").strip()
            out.append(f"{m.group(1)} {title}" if title else "")
            continue
        if (m := RE_BOLD_LINE.match(ln)) and _is_title_like(m.group(1)):
            out.append(f"### {m.group(1).strip()}")
            continue
        if (m := RE_NUM_TITLE.match(ln)) and _is_title_like(m.group(2)):
            out.append(f"### {m.group(1)} {m.group(2).strip()}")
            continue
        out.append(ln.replace("**", "").replace("__", ""))

    text = "\n".join(out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def main() -> None:
    C.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(C.MANIFEST.read_text())
    for d in manifest:
        raw = (C.RAW_DIR / d["file"]).read_text(encoding="utf-8")
        cleaned = clean_markdown(raw)
        (C.CLEAN_DIR / d["file"]).write_text(cleaned, encoding="utf-8")
        d["clean_chars"] = len(cleaned)
        d["headings"] = sum(1 for ln in cleaned.split("\n") if ln.startswith("#"))
        print(f"  {d['app']:12} {d['doc_type']:17} {len(raw):>7,} → {len(cleaned):>7,} chars, {d['headings']:>3} headings")
    C.MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
