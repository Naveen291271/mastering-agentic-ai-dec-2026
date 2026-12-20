"""Offline unit tests (no network). Run: uv run pytest -q"""
import json

import pytest

from fpd import chunking as K
from fpd import config as C
from fpd.clean import clean_markdown
from fpd.generator import citations, is_refusal
from fpd.ingest import english_ratio, quality_problems
from fpd.retriever import detect_apps, rrf


def test_clean_normalises_headings_and_links():
    raw = "Title\n=====\n\n**1\\. Your Account**\n\nSee [our policy](https://x.com/p).\n\n2. Payments\n\nText."
    out = clean_markdown(raw)
    assert "# Title" in out and "### 1. Your Account" in out and "### 2. Payments" in out
    assert "our policy" in out and "https://" not in out


def test_quality_gate_rejects_login_wall_and_foreign_text():
    assert quality_problems("Log in or sign up\nCountry/Region\n" + "x " * 5000)
    assert english_ratio("Les services que nous fournissons et comment nos services sont financés " * 50) < 0.15
    assert english_ratio("You agree that we may use the content you post on the service " * 50) > 0.15


@pytest.mark.parametrize("q,apps,other", [
    ("Can Instagram use my photos?", ["Instagram"], []),
    ("Do Netflix and Spotify let me cancel?", ["Netflix", "Spotify"], []),
    ("What is Uber's fee?", [], ["uber"]),
    ("Is my stuff on X private?", ["X (Twitter)"], []),
    ("Is the box on the next screen?", [], []),
])
def test_detect_apps(q, apps, other):
    found, others = detect_apps(q)
    assert found == apps and others == other


def test_rrf_rewards_agreement():
    a = [{"id": "x"}, {"id": "y"}]
    b = [{"id": "y"}, {"id": "z"}]
    assert rrf([a, b])[0]["id"] == "y"


def test_citations_and_refusal():
    assert citations("Yes [1], and also [3].") == [1, 3]
    assert is_refusal(C.NOT_FOUND + " The passages mention discounts [2].")
    assert not is_refusal("Yes, you can cancel anytime [1].")


@pytest.mark.skipif(not (C.CHUNK_DIR / "C1_struct.jsonl").exists(), reason="chunks not built")
def test_chunks_offsets_and_token_cap():
    for c in K.load("C1_struct"):
        body = c["text"].split("\n", 1)[1].strip()
        assert (C.CLEAN_DIR / c["file"]).read_text()[c["start"]:c["end"]].strip() == body
        assert c["tokens"] <= C.MAX_CHUNK_TOKENS + 10
        assert K.est_wordpiece(c["text"]) < 512


@pytest.mark.skipif(not (C.EVAL_DIR / "golden_set.json").exists(), reason="no golden set")
def test_golden_quotes_exist_verbatim():
    from fpd.metrics import load_golden
    g = load_golden()                         # raises if any quote is not verbatim in its file
    assert len(g) == 56
    assert sum(q["split"] == "dev" for q in g) == 28
    assert sum(not q["answerable"] for q in g) == 18
