"""Step 3: chunking strategies. Every chunk keeps start/end character offsets into the
cleaned document, so evaluation can check overlap with gold evidence independently of
how the text was cut.

Strategies (compared in fpd.chunk_study):
  A_fixed         fixed 350-token windows, 50-token overlap, ignores structure
  C1_struct       Markdown sections, small ones packed together, big ones split recursively
  C2_struct_path  C1 + the heading path written into the chunk text ("Netflix › Terms › 2. Subscription")
  D_semantic      break where meaning shifts between neighbouring sentences (embedding distance)

All strategies prefix "App › Doc type" so the comparison isolates the cutting method.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

import numpy as np
import tiktoken

from fpd import config as C

ENC = tiktoken.get_encoding(C.TOKENIZER)
STRATEGIES = ["A_fixed", "C1_struct", "C2_struct_path", "D_semantic"]
RE_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.M)
SEP = " › "


@dataclass
class Chunk:
    id: str
    strategy: str
    file: str
    app: str
    doc_type: str
    section: str
    start: int          # char offset into data/clean/<file>
    end: int
    text: str           # what gets embedded (prefix + body)
    tokens: int
    source_url: str
    version_date: str


def ntok(s: str) -> int:
    return len(ENC.encode(s))


def _prefix(doc: dict, section: str = "", with_path: bool = False) -> str:
    parts = [doc["app"], doc["doc_type"]] + ([section] if with_path and section else [])
    return SEP.join(parts) + "\n"


def _make(doc, strategy, i, start, end, body, section, prefix) -> Chunk:
    text = prefix + body.strip()
    return Chunk(
        id=f"{strategy}:{doc['file'].removesuffix('.md')}:{i:04d}",
        strategy=strategy, file=doc["file"], app=doc["app"], doc_type=doc["doc_type"],
        section=section, start=start, end=end, text=text, tokens=ntok(text),
        source_url=doc["source_url"], version_date=doc.get("version_date") or "",
    )


# ---------- A: fixed token windows ----------
def chunk_fixed(doc: dict, text: str) -> list[Chunk]:
    prefix = _prefix(doc)
    budget = C.MAX_CHUNK_TOKENS - ntok(prefix)
    toks = ENC.encode(text)
    _, offs = ENC.decode_with_offsets(toks)
    offs = list(offs) + [len(text)]
    out, i, step = [], 0, budget - C.CHUNK_OVERLAP
    for n, s in enumerate(range(0, len(toks), step)):
        e = min(s + budget, len(toks))
        a, b = offs[s], offs[e]
        out.append(_make(doc, "A_fixed", n, a, b, text[a:b], "", prefix))
        if e == len(toks):
            break
    return out


# ---------- C: structure-aware ----------
def sections(text: str) -> list[tuple[int, int, str]]:
    """(start, end, heading_path) for every section; preamble before the first heading included."""
    marks = [(m.start(), len(m.group(1)), m.group(2).strip()) for m in RE_HEADING.finditer(text)]
    out, stack = [], []
    if not marks or marks[0][0] > 0:
        out.append((0, marks[0][0] if marks else len(text), ""))
    for k, (pos, level, title) in enumerate(marks):
        stack = [s for s in stack if s[0] < level] + [(level, title)]
        end = marks[k + 1][0] if k + 1 < len(marks) else len(text)
        path = SEP.join(t for lvl, t in stack if lvl > 1) or stack[-1][1]
        out.append((pos, end, path))
    return [s for s in out if text[s[0]:s[1]].strip()]


def _atoms(text: str, s: int, e: int, budget: int) -> list[tuple[int, int]]:
    """Cut [s, e) into pieces that each fit the budget, preferring paragraph, then line,
    then sentence boundaries, then fixed token windows. Pieces are exact slices."""
    if ntok(text[s:e]) <= budget:
        return [(s, e)]
    for pat in (r"\n\s*\n", r"\n", r"(?<=[.!?;:])\s+"):
        cuts = [m.end() for m in re.finditer(pat, text[s:e])]
        if cuts:
            bounds = [s] + [s + c for c in cuts if 0 < c < e - s] + [e]
            pieces = [(a, b) for a, b in zip(bounds, bounds[1:]) if text[a:b].strip()]
            if len(pieces) > 1:
                return [p for a, b in pieces for p in _atoms(text, a, b, budget)]
    toks = ENC.encode(text[s:e])
    _, offs = ENC.decode_with_offsets(toks)
    offs = list(offs) + [e - s]
    return [(s + offs[i], s + offs[min(i + budget, len(toks))]) for i in range(0, len(toks), budget)]


def pack_spans(text: str, s: int, e: int, budget: int, overlap: int) -> list[tuple[int, int]]:
    """Greedy pack of atoms into windows <= budget tokens; each window re-starts with the
    trailing atoms of the previous one (up to `overlap` tokens) for context continuity."""
    atoms = _atoms(text, s, e, budget)
    out, i = [], 0
    while i < len(atoms):
        j = i
        while j + 1 < len(atoms) and ntok(text[atoms[i][0]:atoms[j + 1][1]]) <= budget:
            j += 1
        out.append((atoms[i][0], atoms[j][1]))
        if j + 1 >= len(atoms):
            break
        k = j + 1                                    # next window start: back off for overlap
        while k - 1 > i and ntok(text[atoms[k - 1][0]:atoms[j][1]]) <= overlap:
            k -= 1
        i = k
    return out


def _clean_path(doc: dict, path: str) -> str:
    parts = [p for p in path.split(SEP) if p]
    while parts and (parts[0].lower() in {doc["doc_type"].lower(), doc["app"].lower()}
                     or re.fullmatch(r"(?i).*(terms of (use|service)|privacy (policy|statement|notice)).*", parts[0])):
        parts = parts[1:]
    return SEP.join(parts)


def chunk_struct(doc: dict, text: str, with_path: bool) -> list[Chunk]:
    strategy = "C2_struct_path" if with_path else "C1_struct"
    out: list[Chunk] = []
    secs = [(s, e, _clean_path(doc, p)) for s, e, p in sections(text)]
    # 1) pack small neighbouring sections; a tiny leftover is glued onto the next section
    groups: list[list] = []
    for s, e, path in secs:
        budget = C.MAX_CHUNK_TOKENS - ntok(_prefix(doc, path, with_path))
        if groups and ntok(text[groups[-1][0]:e]) <= budget:
            groups[-1][1] = e
        elif groups and ntok(text[groups[-1][0]:groups[-1][1]]) < 80:
            groups[-1][1] = e; groups[-1][2] = path     # tiny heading-only leftover: merge forward
        else:
            groups.append([s, e, path])
    # 2) split any group still over budget into overlapping windows
    for s, e, path in groups:
        prefix = _prefix(doc, path, with_path)
        for a, b in pack_spans(text, s, e, C.MAX_CHUNK_TOKENS - ntok(prefix), C.CHUNK_OVERLAP):
            out.append(_make(doc, strategy, len(out), a, b, text[a:b], path, prefix))
    return out


# ---------- D: semantic ----------
RE_SENT = re.compile(r"(?<=[.!?:;])\s+(?=[A-Z(\"“•*-])|\n{2,}")


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in RE_SENT.finditer(text):
        if text[start:m.start()].strip():
            spans.append((start, m.start()))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def chunk_semantic(doc: dict, text: str, embed_fn, pct: float = 95) -> list[Chunk]:
    """Breakpoints where cosine distance between neighbouring 3-sentence windows is in the
    top (100-pct)% for this document; hard cap at the token budget."""
    prefix = _prefix(doc)
    budget = C.MAX_CHUNK_TOKENS - ntok(prefix)
    spans = sentence_spans(text)
    windows = [text[spans[max(i - 1, 0)][0]:spans[min(i + 1, len(spans) - 1)][1]] for i in range(len(spans))]
    vecs = np.asarray(embed_fn(windows), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    dist = 1 - np.sum(vecs[:-1] * vecs[1:], axis=1)
    thr = float(np.percentile(dist, pct)) if len(dist) else 1.0
    out, cur_start, cur_end = [], spans[0][0], spans[0][0]
    for i, (s, e) in enumerate(spans):
        if ntok(text[s:e]) > budget:                  # a single giant "sentence": hard split
            if cur_end > cur_start:
                out.append(_make(doc, "D_semantic", len(out), cur_start, cur_end, text[cur_start:cur_end], "", prefix))
            for sub in chunk_fixed({**doc}, text[s:e]):
                out.append(_make(doc, "D_semantic", len(out), s + sub.start, s + sub.end, text[s + sub.start:s + sub.end], "", prefix))
            cur_start = cur_end = e
            continue
        if cur_end > cur_start and ntok(text[cur_start:e]) > budget:
            out.append(_make(doc, "D_semantic", len(out), cur_start, cur_end, text[cur_start:cur_end], "", prefix))
            cur_start = s
        cur_end = e
        if i < len(dist) and dist[i] >= thr:
            out.append(_make(doc, "D_semantic", len(out), cur_start, cur_end, text[cur_start:cur_end], "", prefix))
            cur_start = cur_end = spans[i + 1][0]
    if cur_end > cur_start:
        out.append(_make(doc, "D_semantic", len(out), cur_start, cur_end, text[cur_start:cur_end], "", prefix))
    return out


def chunk_all(strategy: str, embed_fn=None) -> list[Chunk]:
    manifest = json.loads(C.MANIFEST.read_text())
    out: list[Chunk] = []
    for doc in manifest:
        text = (C.CLEAN_DIR / doc["file"]).read_text(encoding="utf-8")
        if strategy == "A_fixed":
            out += chunk_fixed(doc, text)
        elif strategy == "C1_struct":
            out += chunk_struct(doc, text, with_path=False)
        elif strategy == "C2_struct_path":
            out += chunk_struct(doc, text, with_path=True)
        elif strategy == "D_semantic":
            out += chunk_semantic(doc, text, embed_fn)
        else:
            raise ValueError(strategy)
    return out


def save(chunks: list[Chunk], strategy: str) -> None:
    C.CHUNK_DIR.mkdir(parents=True, exist_ok=True)
    with open(C.CHUNK_DIR / f"{strategy}.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")


def load(strategy: str) -> list[dict]:
    return [json.loads(l) for l in open(C.CHUNK_DIR / f"{strategy}.jsonl", encoding="utf-8")]


def est_wordpiece(text: str) -> int:
    """Rough WordPiece token estimate for the sparse model's 512 limit."""
    return int(len(re.findall(r"\w+|[^\w\s]", text)) * 1.15)


def stats(chunks: list[Chunk]) -> dict:
    t = np.array([c.tokens for c in chunks])
    return {"chunks": len(chunks), "avg_tokens": round(float(t.mean()), 1), "p95_tokens": int(np.percentile(t, 95)),
            "max_tokens": int(t.max()), "min_tokens": int(t.min()),
            "max_wordpiece_est": max(est_wordpiece(c.text) for c in chunks)}
