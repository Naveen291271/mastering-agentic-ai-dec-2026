"""Central configuration. Every tunable number lives here so experiments and docs stay in sync."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Corporate TLS inspection (e.g. Cloudflare WARP) installs a root cert in the OS store.
# truststore makes Python trust the OS store instead of only certifi's bundle.
# Disable with USE_TRUSTSTORE=0 (e.g. on Streamlit Community Cloud).
if os.getenv("USE_TRUSTSTORE", "1") == "1":
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # pragma: no cover - optional
        pass

DATA = ROOT / "data"
RAW_DIR = DATA / "raw"
CLEAN_DIR = DATA / "clean"
CHUNK_DIR = DATA / "chunks"
CACHE_DIR = DATA / "cache"
EVAL_DIR = ROOT / "eval"
MANIFEST = DATA / "manifest.json"

# ---------- Corpus ----------
OTA_REPO = "OpenTermsArchive/contrib-versions"
OTA_BRANCH = "main"
# Folder name in the archive -> display name
APPS: dict[str, str] = {
    "Instagram": "Instagram",
    "WhatsApp": "WhatsApp",
    "Telegram": "Telegram",
    "Netflix": "Netflix",
    "Spotify": "Spotify",
    "Amazon.com": "Amazon",
    "YouTube": "YouTube",
    "TikTok": "TikTok",
    "Snapchat": "Snapchat",
    "Twitter": "X (Twitter)",
    "LinkedIn": "LinkedIn",
    "Zoom": "Zoom",
    "Reddit": "Reddit",
    "Discord": "Discord",
    "Pinterest": "Pinterest",
}
DOC_TYPES = ["Terms of Service", "Privacy Policy"]

# Words a user might type for each app (used for metadata filtering). Matched case-insensitively
# on word boundaries. Ambiguous everyday words ("snap", "zoom", "x") are in APP_CONTEXT_PATTERNS instead.
APP_ALIASES: dict[str, list[str]] = {
    "Instagram": ["instagram", "insta"],
    "WhatsApp": ["whatsapp", "whats app"],
    "Telegram": ["telegram"],
    "Netflix": ["netflix"],
    "Spotify": ["spotify"],
    "Amazon": ["amazon"],
    "YouTube": ["youtube"],
    "TikTok": ["tiktok", "tik tok"],
    "Snapchat": ["snapchat"],
    "X (Twitter)": ["twitter", "tweet", "tweets", "x.com"],
    "LinkedIn": ["linkedin"],
    "Zoom": [],
    "Reddit": ["reddit", "subreddit"],
    "Discord": ["discord"],
    "Pinterest": ["pinterest"],
}
# Case-SENSITIVE regexes (on the original question) for names that are also ordinary words.
APP_CONTEXT_PATTERNS: dict[str, list[str]] = {
    "Snapchat": [r"\bSnap\b(?!\s+(a|the|it|some)\b)", r"\bsnaps?\s+(app|account|map|streak)"],
    "Zoom": [r"\bZoom\b(?!\s+(in|out|into)\b)", r"\bzoom\s+(app|meeting|meetings|call|calls|account|recording|webinar)s?\b"],
    "X (Twitter)": [r"\bX\b(?=\s*(\(|app|account|premium|posts?|terms|privacy|'s|’s|$|\?|,|\.))",
                    r"\b(on|from|using|use|about|of|and|vs\.?|versus|does|do|can|will|did|would|is|has)\s+X\b",
                    r"\bX\s+(do|does|did|use|uses|collect|collects|share|shares|sell|sells|own|owns|keep|keeps|let|lets|"
                    r"allow|allows|store|stores|have|has|know|knows|track|tracks|delete|deletes|ban|bans|pay|pays)\b"],
}

# ---------- Pinecone ----------
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY", "")
PC_CLOUD, PC_REGION = "aws", "us-east-1"
DENSE_INDEX = "fpd-dense"
SPARSE_INDEX = "fpd-sparse"
DENSE_MODEL = "llama-text-embed-v2"       # 1024-d, max 2048 tokens
DENSE_DIM = 1024
SPARSE_MODEL = "pinecone-sparse-english-v0"  # max 512 tokens -> chunks must stay under this
RERANK_MODEL = "bge-reranker-v2-m3"       # max 1024 tokens per (query, passage) pair
TEXT_FIELD = "chunk_text"
ACTIVE_NAMESPACE = "D_semantic"  # chunking winner under the full pipeline (eval/finalists.json)

# ---------- Chunking ----------
MAX_CHUNK_TOKENS = 350   # incl. prefix; safety margin under the 512-token sparse limit
CHUNK_OVERLAP = 50
TOKENIZER = "cl100k_base"

# ---------- Retrieval ----------
TOP_K_FINAL = 5          # passages given to the LLM
TOP_K_CANDIDATES = 20    # per retriever before fusion / rerank
RRF_K = 60               # Reciprocal Rank Fusion constant
SPARSE_WEIGHT = 0.5      # keyword list weight in RRF (dense = 1.0); tuned on dev

# ---------- Generation (OpenRouter) ----------
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
LLM_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"  # pinned (most available free model in testing)
# Free models get congested upstream (HTTP 429); fall back in order. The model that actually
# answered is logged with every answer and eval row.
LLM_FALLBACKS = ["nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-26b-a4b-it:free", "google/gemma-4-31b-it:free", "z-ai/glm-5.3:free"]
LLM_TEMPERATURE = 0.0
LLM_MAX_TOKENS = 1500          # room for free 'thinking' models, which spend tokens reasoning first
LLM_REASONING = {"effort": "low", "exclude": True}   # think briefly; don't return the reasoning text

NOT_FOUND = "I couldn't find this in the documents."
# Refusal gate: if the best reranked passage scores below this, refuse without calling the LLM.
# Dev tuning showed unanswerable near-miss questions still score high (relevant-looking
# passages exist), so the gate is only a safety net for gibberish; the LLM handles near-misses.
RERANK_MIN_SCORE = 0.0169   # tuned on dev (eval/ablation.json → gate.threshold)


def require_keys() -> None:
    missing = [k for k, v in {"PINECONE_API_KEY": PINECONE_API_KEY, "OPENROUTER_API_KEY": OPENROUTER_API_KEY}.items() if not v]
    if missing:
        raise RuntimeError(f"Missing {', '.join(missing)} in .env (see .env.example)")
