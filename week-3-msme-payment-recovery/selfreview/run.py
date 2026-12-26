"""Self-review agent: a production-readiness gate. It inspects the code, the UI, the evals and the docs, scores the
project 0-100 against a fixed rubric, and lists what to fix. Target: >= 95.

  uv run python -m selfreview.run              # full (re-runs tests, lint, UI smoke; reads latest eval results)
  uv run python -m selfreview.run --llm        # + AI code reviewers (4 expert personas) that add findings to triage

Rubric (weights sum to 100). Each component scores 0..1:
  tests 15 · coverage 10 · lint 5 · secrets 5 · deterministic evals 15 · retrieval evals 10 · robustness 5 ·
  AI draft evals 15 · UI smoke 10 · docs 5 · expert-review findings resolved 5
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "docs/ARCHITECTURE.md", "docs/EVALS.md", "docs/REVIEWS.md", "docs/PROMPTS_USED.md",
        "docs/ITERATIONS.md", "docs/SUBMISSION.md", "docs/BUILD_JOURNAL.md"]
WEIGHTS = {"tests": 15, "coverage": 10, "lint": 5, "secrets": 5, "det_evals": 15, "rag_evals": 10, "robustness": 5,
           "ai_drafts": 15, "ui_smoke": 10, "docs": 5, "reviews": 5}
SECRET_PATTERNS = [r"sk-or-v1-[A-Za-z0-9]{20,}", r"lsv2_pt_[A-Za-z0-9_]{20,}", r"pcsk_[A-Za-z0-9_]{20,}", r"sk-[A-Za-z0-9]{32,}"]


def sh(cmd: str, env: dict | None = None, timeout: int = 900) -> tuple[int, str]:
    e = {**os.environ, "DUESPILOT_OFFLINE": "1", "LANGSMITH_TRACING": "false", **(env or {})}
    p = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, env=e, timeout=timeout)  # noqa: S602 - fixed local commands
    return p.returncode, (p.stdout + p.stderr)


def check_tests() -> tuple[float, str, float]:
    code, out = sh("uv run pytest -q --cov=duespilot --cov-report=term 2>&1")
    m = re.search(r"(\d+) passed", out)
    f = re.search(r"(\d+) failed", out)
    passed, failed = int(m.group(1)) if m else 0, int(f.group(1)) if f else 0
    tot = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", out)
    cov = int(tot.group(1)) / 100 if tot else 0.0
    core = {}
    for mod in ("rules", "interest", "ladder", "agent/critic", "ledger", "agent/templates"):
        mm = re.search(rf"duespilot/{re.escape(mod)}\.py\s+\d+\s+\d+\s+(\d+)%", out)
        core[mod] = int(mm.group(1)) if mm else 0
    core_avg = sum(core.values()) / len(core) / 100
    score = passed / (passed + failed) if passed + failed else 0
    return score, f"{passed} passed, {failed} failed · total coverage {cov:.0%} · core modules {core}", min(core_avg / 0.9, 1.0)


def check_lint() -> tuple[float, str]:
    code, out = sh("uv run ruff check duespilot app evals selfreview tests --output-format concise 2>&1")
    n = len([ln for ln in out.splitlines() if re.match(r".+:\d+:\d+: ", ln)])
    return max(0.0, 1 - n / 20), f"{n} lint findings" + ("" if n == 0 else f" (first: {out.splitlines()[0][:140]})")


def check_secrets() -> tuple[float, str]:
    hits = []
    for p in ROOT.rglob("*"):
        if p.is_dir() or any(x in p.parts for x in (".venv", "runtime", ".git", "__pycache__", ".pytest_cache")) or p.name == ".env":
            continue
        if p.suffix in {".pdf", ".xlsx", ".png", ".db", ".pyc"}:
            continue
        try:
            t = p.read_text(errors="ignore")
        except Exception:  # noqa: S112
            continue
        for pat in SECRET_PATTERNS:
            if re.search(pat, t):
                hits.append(str(p.relative_to(ROOT)))
    gi = (ROOT.parent / ".gitignore").read_text() if (ROOT.parent / ".gitignore").exists() else ""
    env_ignored = ".env" in gi
    ok = not hits and env_ignored
    return (1.0 if ok else 0.0), ("no secrets in files; .env is gitignored" if ok else f"secrets found in {hits} / env_ignored={env_ignored}")


def check_ui() -> tuple[float, str]:
    code, out = sh("uv run pytest -q tests/test_ui.py 2>&1")
    m = re.search(r"(\d+) passed", out)
    f = re.search(r"(\d+) failed", out)
    p, fl = int(m.group(1)) if m else 0, int(f.group(1)) if f else 0
    return (p / (p + fl) if p + fl else 0), f"{p} UI checks passed, {fl} failed (all 8 pages, seeded workspace, full run → approve → follow-ups flow)"


def eval_scores() -> dict:
    f = ROOT / "evals" / "results" / "latest.json"
    if not f.exists():
        return {}
    res = json.loads(f.read_text())["results"]
    out = {}
    det = [r for r in res if r["name"].startswith(("Eligibility", "Statutory", "Escalation"))]
    rag = [r for r in res if r["name"].startswith("Law retrieval")]
    rob = [r for r in res if r["name"].startswith("Robustness")]
    ai = [r for r in res if r["name"].startswith("Message drafts")]
    def frac(rs):
        return sum(min(r["score"] / r["target"], 1.0) for r in rs) / len(rs) if rs else 0.0
    out["det_evals"] = (frac(det), " · ".join(f"{r['name'].split('(')[0].strip()}: {r['score']:.0%}" for r in det))
    out["rag_evals"] = (frac(rag), " · ".join(f"{r['name']}: {r['score']:.0%}" for r in rag))
    out["robustness"] = (frac(rob), " · ".join(f"{r['passed']}/{r['total']}" for r in rob))
    out["ai_drafts"] = (frac(ai), " · ".join(f"{r['score']:.0%} ({r['passed']}/{r['total']}); critic first try {r.get('critic_first_try', 0):.0%}; "
                                              f"judge pass {r.get('judge_pass_ai_drafts', 0):.0%}; template fallbacks {r.get('template_fallbacks')}" for r in ai) or "not run")
    return out


def check_docs() -> tuple[float, str]:
    ok = [d for d in DOCS if (ROOT / d).exists() and len((ROOT / d).read_text().split()) > 80]
    missing = [d for d in DOCS if d not in ok]
    return len(ok) / len(DOCS), f"{len(ok)}/{len(DOCS)} docs complete" + (f"; missing/short: {missing}" if missing else "")


def check_reviews() -> tuple[float, str]:
    f = ROOT / "docs" / "REVIEWS.md"
    if not f.exists():
        return 0.0, "docs/REVIEWS.md missing"
    t = f.read_text()
    rows = [ln for ln in t.splitlines() if ln.startswith("|") and re.search(r"\|\s*(High|Medium|Low)\s*\|", ln)]
    high_open = [ln for ln in rows if re.search(r"\|\s*High\s*\|", ln) and "Fixed" not in ln and "Accepted" not in ln]
    med_open = [ln for ln in rows if re.search(r"\|\s*Medium\s*\|", ln) and "Fixed" not in ln and "Accepted" not in ln]
    score = 1.0 if not high_open else 0.0
    score = score - 0.1 * len(med_open)
    return max(score, 0.0), f"{len(rows)} findings triaged · open: {len(high_open)} high, {len(med_open)} medium"


PERSONAS = {
    "AI engineer": ("duespilot/agent/graph.py", "duespilot/workflow.py", "data/build_demo_seed.py"),
    "CA / MSME-law specialist": ("duespilot/law/sources.py", "duespilot/delivery.py", "duespilot/agent/templates.py"),
    "Product manager": ("app/views/approvals.py", "app/views/followups.py", "app/views/law.py"),
    "Security reviewer": ("app/components.py", "app/ui.py", "duespilot/store.py"),
}


def llm_reviews() -> list[dict]:
    from pydantic import BaseModel

    from duespilot import config as C
    from duespilot.llm import LLMUnavailable, structured

    os.environ["DUESPILOT_OFFLINE"] = "0"
    C.OFFLINE = False

    class Finding(BaseModel):
        severity: str
        file: str
        issue: str
        fix: str

    class Review(BaseModel):
        findings: list[Finding]

    out = []
    for persona, files in PERSONAS.items():
        code = "\n\n".join(f"### {f}\n{(ROOT / f).read_text()[:14000]}" for f in files)
        sys_p = (f"You are a senior {persona} reviewing a production AI agent that helps Indian micro/small businesses recover "
                 "overdue invoices (MSMED Act 2006). Find REAL defects only (bugs, legal errors, security, UX blockers). "
                 "severity in High/Medium/Low. Max 6 findings. Be specific and cite the function.")
        try:
            r, _ = structured(sys_p, code, Review, purpose=f"selfreview:{persona}", models=[C.JUDGE_MODEL, C.PRIMARY_MODEL], max_tokens=12000)
            out += [{"persona": persona, **f.model_dump()} for f in r.findings]
        except LLMUnavailable as e:
            out.append({"persona": persona, "severity": "Low", "file": "-", "issue": f"review unavailable: {e}", "fix": "-"})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    comp: dict[str, tuple[float, str]] = {}
    t_score, t_msg, cov_core = check_tests()
    comp["tests"] = (t_score, t_msg)
    comp["coverage"] = (cov_core, "core modules (rules, interest, ladder, critic, ledger, templates) vs 90% target")
    comp["lint"] = check_lint()
    comp["secrets"] = check_secrets()
    comp.update(eval_scores())
    comp["ui_smoke"] = check_ui()
    comp["docs"] = check_docs()
    comp["reviews"] = check_reviews()
    total = sum(WEIGHTS[k] * comp.get(k, (0.0, ""))[0] for k in WEIGHTS)
    findings = llm_reviews() if a.llm else []
    lines = ["# DuesPilot: self-review (production-readiness gate)", "",
             f"*Run {time.strftime('%Y-%m-%d %H:%M')} · {round(time.time() - t0)}s · threshold 95*", "",
             f"## Score: **{total:.1f} / 100** {'✅ PASS' if total >= 95 else '❌ below 95: fix the items below'}", "",
             "| Component | Weight | Score | Points | Evidence |", "|---|---|---|---|---|"]
    for k, w in WEIGHTS.items():
        s, msg = comp.get(k, (0.0, "not measured"))
        lines.append(f"| {k.replace('_', ' ')} | {w} | {s:.0%} | {w * s:.1f} | {msg} |")
    todo = [k for k in WEIGHTS if comp.get(k, (0, ""))[0] < 0.999]
    lines += ["", "## What to improve", ""] + ([f"- **{k}**: {comp.get(k, (0, 'not measured'))[1]}" for k in todo] or ["- Nothing below full marks."])
    if findings:
        lines += ["", "## AI expert reviewers: new findings (triage these into docs/REVIEWS.md)", "", "| Persona | Severity | File | Issue | Suggested fix |", "|---|---|---|---|---|"]
        lines += [f"| {f['persona']} | {f['severity']} | {f['file']} | {f['issue']} | {f['fix']} |" for f in findings]
        (ROOT / "selfreview" / "llm_findings.json").write_text(json.dumps(findings, indent=1))
    (ROOT / "docs" / "SELF_REVIEW.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:20 + len(WEIGHTS)]))


if __name__ == "__main__":
    main()
