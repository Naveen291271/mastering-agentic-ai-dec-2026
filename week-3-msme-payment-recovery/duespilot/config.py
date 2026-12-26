"""Central settings. Every tunable number lives here (no magic numbers in the code)."""
from __future__ import annotations

import os
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Corporate proxies (e.g. Cloudflare WARP) need the OS certificate store.
if os.getenv("USE_TRUSTSTORE", "1") == "1":
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: S110 - optional dependency, safe to skip
        pass

DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic"
LAW_DIR = DATA_DIR / "law"
RUNTIME_DIR = Path(os.getenv("DUESPILOT_RUNTIME", ROOT / "runtime"))
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("DUESPILOT_DB", RUNTIME_DIR / "duespilot.db"))
CHECKPOINT_DB = RUNTIME_DIR / "checkpoints.db"
LLM_CACHE_DB = RUNTIME_DIR / "llm_cache.db"

# ---- Law (MSMED Act 2006 / Income-tax Act 2025) ----
OBJECTION_WINDOW_DAYS = 15  # s.2(b): no written objection within 15 days -> deemed acceptance on delivery
DEFAULT_CREDIT_DAYS = 15  # s.15: no agreement -> pay within 15 days of acceptance
MAX_CREDIT_DAYS = 45  # s.15 proviso: agreed period can never exceed 45 days
INTEREST_MULTIPLIER = 3  # s.16: 3 x Bank Rate, compound, monthly rests
LIMITATION_YEARS = 3  # Limitation Act: flag very old dues for an advocate
COVERED_CATEGORIES = ("micro", "small")  # s.2(n): "supplier" = micro or small (not medium)

# ---- Escalation ladder thresholds (days overdue) ----
LADDER_DAYS = {"friendly": 1, "firm": 16, "tax_note": 46, "legal_notice": 76, "odr": 121}
MIN_GAP_DAYS_BETWEEN_STEPS = 7  # never chase the same buyer twice within a week
LEGAL_NOTICE_WAIT_DAYS = 15  # notice gives 15 days before an ODR reference
WAIVER_WINDOW_DAYS = 10  # "pay principal within N days and we waive interest" (only steps 2-3; owner approves each offer)

# ---- AI models (OpenRouter) ----
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
PRIMARY_MODEL = os.getenv("DUESPILOT_MODEL", "deepseek/deepseek-v4.1-flash")
FALLBACK_MODELS = ["z-ai/glm-5.3:free", "nvidia/nemotron-3.5-super-vl:free"]
JUDGE_MODEL = os.getenv("DUESPILOT_JUDGE_MODEL", "anthropic/claude-haiku-5.5")  # different family from the writer
LLM_TIMEOUT_S = 60
LLM_MAX_RETRIES = 2
LLM_TEMPERATURE = 0.3
BUDGET_STOP_USD = float(os.getenv("DUESPILOT_BUDGET_USD", "6.0"))
PRICES_PER_M = {  # USD per 1M tokens (input, output); used by the budget guard
    "deepseek/deepseek-v4.1-flash": (0.05, 0.24),
    "openai/gpt-5-nano": (0.05, 0.40),
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
}
OFFLINE = os.getenv("DUESPILOT_OFFLINE", "0") == "1"

# ---- RAG (law corpus) ----
PINECONE_INDEX = "duespilot-law"
PINECONE_NAMESPACE = "law-v1"
EMBED_MODEL = "llama-text-embed-v2"
RERANK_MODEL = "bge-reranker-v2-m3"
# Free-tier rerank quotas are per model per month (500 requests). Chain: when one is exhausted, use the next;
# when all are exhausted, the local BM25 search takes over. Each model scores on its own scale -> its own gate.
RERANK_MODELS = ["pinecone-rerank-v0", "bge-reranker-v2-m3"]
RERANK_GATES = {"bge-reranker-v2-m3": 0.010, "pinecone-rerank-v0": 0.0005}
RETRIEVE_TOP_K = 12
RERANK_TOP_N = 4
RAG_GATE = 0.010  # best rerank score below this -> "not found" (tuned on evals/datasets/rag.json; v1 0.05 refused real questions)

DEMO_TODAY = date(2026, 12, 28)  # fixed "today" for the demo so numbers are reproducible


def today() -> date:
    """The app's notion of today (fixed for the demo, overridable with DUESPILOT_TODAY=YYYY-MM-DD)."""
    v = os.getenv("DUESPILOT_TODAY")
    return date.fromisoformat(v) if v else DEMO_TODAY


@lru_cache(maxsize=1)
def bank_rates() -> list[tuple[date, float, str]]:
    raw = yaml.safe_load((ROOT / "config" / "bank_rate.yaml").read_text())["rates"]
    rows = [(r["effective_from"], float(r["bank_rate"]), r["source"]) for r in raw]
    return sorted(rows)
