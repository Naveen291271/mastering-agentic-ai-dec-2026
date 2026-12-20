"""End-to-end answer evaluation, v1 (naive RAG) vs v2 (final), on a fixed 16-question TEST slice.

Primary metric (declared before running): ANSWER CORRECTNESS
  answerable   → not refused AND the judge finds the key facts in the answer
  unanswerable → refused ("I couldn't find this in the documents")
Secondary: faithfulness (claims supported by the passages, LLM judge), refusal accuracy,
citation validity, latency (cache hits excluded).

  uv run python -m fpd.eval_generation run      # generate answers (cached)
  uv run python -m fpd.eval_generation judge    # batched LLM judge
  uv run python -m fpd.eval_generation report
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import re
import sys

from langchain_core.messages import HumanMessage, SystemMessage

from fpd import config as C
from fpd import metrics as M
from fpd.generator import PROMPT_V1, PROMPT_V2, _llm, citations, format_passages, is_refusal
from fpd.pipeline import ask
from fpd.retriever import ABLATION, RetrievalConfig

OUT = C.EVAL_DIR / "generation.json"
SYSTEMS = {"v1": (ABLATION[0], PROMPT_V1), "v2": (RetrievalConfig(), PROMPT_V2)}
JUDGE_MODELS = ["z-ai/glm-5.3:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-31b-it:free"]


def subset() -> list[dict]:
    test = M.load_golden("test")
    want = {"compare": 3, "exact_term": 2, "ambiguous": 2, "unanswerable": 9, "single": 6}
    out = []
    for t, n in want.items():
        out += [q for q in test if q["type"] == t][:n]
    return out


def run() -> None:
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    for q in subset():
        for name, (cfg, prompt) in SYSTEMS.items():
            key = f"{q['id']}:{name}"
            if data.get(key, {}).get("answer") or data.get(key, {}).get("refused_by_gate"):
                continue
            o = ask(q["question"], cfg, prompt, deadline_s=240)
            if o.get("error"):
                print(f"{key}: ERROR {o['error'][:80]} (stopping; rerun later)")
                OUT.write_text(json.dumps(data, indent=2))
                return
            data[key] = {"id": q["id"], "system": name, "type": q["type"], "answerable": q["answerable"],
                         "question": q["question"], "answer": o.get("answer", ""), "model": o.get("model", ""),
                         "cached": o.get("cached", False), "rerank_cached": o.get("rerank_cached", False),
                         "refused_by_gate": bool(o.get("refused")),
                         "retrieval_ms": o.get("retrieval_ms"), "generation_ms": o.get("generation_ms"),
                         "passages": format_passages(o.get("hits", [])), "n_hits": len(o.get("hits", [])),
                         "key_facts": q.get("key_facts", [])}
            OUT.write_text(json.dumps(data, indent=2))
            print(f"{key:10} {o.get('model','gate')[:28]:28} {o.get('answer','')[:90]!r}")
    print("done:", len(data))


JUDGE_PROMPT = """You are a strict evaluator of answers from a document Q&A assistant. For EACH item, read the passages the assistant was given, the question, the answer, and the key facts a correct answer must convey (an empty key-facts list means the documents do NOT contain the answer).

Return ONLY a JSON array, one object per item:
{"id": "<item id>", "refused": true|false, "faithful": 1 | 0.5 | 0, "key_facts_found": <integer>, "notes": "<10 words>"}

refused: true if the answer declines / says the information is not in the documents (even if it adds related context).
faithful: 1 = every factual claim is supported by the passages; 0.5 = one minor unsupported detail; 0 = a significant claim not in (or contradicting) the passages. A pure refusal counts as 1.
key_facts_found: how many listed key facts the answer conveys (meaning, not exact words)."""


def _parse_json_array(text: str) -> list[dict]:
    """Salvage every complete {...} verdict, so a reply cut off mid-array still counts."""
    out = []
    for obj in re.findall(r"\{[^{}]*\}", text or ""):
        try:
            out.append(json.loads(obj))
        except json.JSONDecodeError:
            pass
    return out


def judge(batch_size: int = 4, only: set | None = None) -> None:
    """Blind: items get opaque shuffled ids (no system name); verdicts are matched by id;
    the judge model is never the model that wrote the answer."""
    data = json.loads(OUT.read_text())
    todo = [r for r in data.values() if "judge_model" not in r and r.get("answer") and not r.get("refused_by_gate")
            and (only is None or f"{r['id']}:{r['system']}" in only)]
    random.Random(11).shuffle(todo)
    for n, r in enumerate(todo):
        r["_blind"] = f"item{n:03d}"
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        used = {r.get("model") for r in batch}
        def make_body(items):
            return "\n\n".join(
                f"### ITEM id={r['_blind']}\nPASSAGES:\n{r['passages'][:12000]}\nQUESTION: {r['question']}\n"
                f"ANSWER: {r['answer']}\nKEY FACTS: {json.dumps(r['key_facts'])}" for r in items)
        body = make_body(batch)
        for model in [m for m in JUDGE_MODELS if m not in used]:
            try:
                msg = _llm(model).model_copy(update={"max_tokens": 4000, "extra_body": {"reasoning": {"effort": "low", "exclude": True}}}).invoke(
                    [SystemMessage(JUDGE_PROMPT), HumanMessage(body)])
                raw = msg.content or ""
                verdicts = {}
                for v in _parse_json_array(raw):
                    m = re.search(r"item\d{3}", str(v.get("id", "")))
                    if m:
                        verdicts[m.group(0)] = v
            except Exception as e:  # congestion / bad JSON → next judge model
                if "per-day" in str(e) or "free-models-per-day" in str(e):
                    OUT.write_text(json.dumps(data, indent=2))
                    raise SystemExit("daily free-model limit reached; stopping judge")
                print("judge error", model, str(e)[:80])
                continue
            got = [r for r in batch if r["_blind"] in verdicts and "judge_model" not in r]
            if not got:
                Path("eval/judge_debug.txt").open("a").write(f"--- {model}\n{raw[:3000]}\n")
            if got:
                for r in got:
                    v = verdicts[r["_blind"]]
                    r.update({"judge_refused": bool(v.get("refused")), "faithful": float(v.get("faithful", 0)),
                              "key_facts_found": min(int(v.get("key_facts_found", 0)), len(r["key_facts"])),
                              "judge_notes": v.get("notes", ""), "judge_model": model})
                if all("judge_model" in r for r in batch):
                    break
                body = make_body([r for r in batch if "judge_model" not in r])
            print("judge returned incomplete batch", model)
        for r in batch:
            r.pop("_blind", None)
        OUT.write_text(json.dumps(data, indent=2))
        print(f"judged {min(i + batch_size, len(todo))}/{len(todo)}")


def score(r: dict) -> dict:
    """correct = answerable: answered, ALL key facts present and faithful >= 0.5;
                 unanswerable: refused (gate, string match, or judge label)."""
    refused = bool(r.get("refused_by_gate") or is_refusal(r.get("answer", "")) or r.get("judge_refused"))
    faithful = 1.0 if (refused and not r.get("judge_model")) else r.get("faithful")
    if r["answerable"]:
        correct = (not refused) and r.get("key_facts_found", 0) >= len(r["key_facts"]) and (faithful or 0) >= 0.5
    else:
        correct = refused
    cites = citations(r.get("answer", ""))
    live = not r.get("cached") and not r.get("refused_by_gate")      # LLM actually called
    return {"correct": float(correct), "refusal_ok": float(refused != r["answerable"]),
            "faithful": faithful,
            "has_citation": float(bool(cites)) if (r["answerable"] and not refused) else None,
            "citations_valid": float(all(1 <= c <= r["n_hits"] for c in cites)) if cites else None,
            "generation_ms": r.get("generation_ms") if live else None}


def graded(r: dict) -> bool:
    """A row counts only if its correctness is known: judged, or refused by the gate (no LLM text to judge)."""
    return bool(r.get("judge_model") or r.get("refused_by_gate"))


def paired_ids(data: dict) -> list[str]:
    """Questions graded for BOTH systems, so an ungraded answer never counts as wrong."""
    return sorted(q for q in {r["id"] for r in data.values()}
                  if all(f"{q}:{s}" in data and graded(data[f"{q}:{s}"]) for s in SYSTEMS))


def report() -> dict:
    data = json.loads(OUT.read_text())
    ids = set(paired_ids(data))
    out = {"paired_questions": len(ids), "total_questions": len({r["id"] for r in data.values()})}
    for name in SYSTEMS:
        rows = [score(r) for r in data.values() if r["system"] == name and r["id"] in ids]
        lat = sorted(x["generation_ms"] for x in rows if x["generation_ms"])
        out[name] = {"n": len(rows), **{k: M.mean(rows, k) for k in ("correct", "refusal_ok", "faithful", "has_citation", "citations_valid")},
                     "generation_p50_ms": lat[len(lat) // 2] if lat else None, "generation_n_live": len(lat)}
        print(name, out[name])
    out["golden_sha"] = M.golden_hash()
    (C.EVAL_DIR / "generation_summary.json").write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    {"run": run, "judge": judge, "report": report}[sys.argv[1]]()
