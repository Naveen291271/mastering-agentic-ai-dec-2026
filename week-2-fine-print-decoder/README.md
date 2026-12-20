# Fine Print Decoder

**Ask what you agreed to. Get a plain-English answer with the exact clause, or an honest "I couldn't find this".**

A RAG chatbot over the Terms of Service and Privacy Policies of 15 popular apps:
Instagram · WhatsApp · Telegram · Netflix · Spotify · Amazon · YouTube · TikTok · Snapchat · X (Twitter) · LinkedIn · Zoom · Reddit · Discord · Pinterest.

> My RAG app helps everyday app users answer "what did I agree to?" questions from the Terms of Service and Privacy Policies of 15 popular apps in a Streamlit chat, with ≥ 85% faithfulness and ≥ 90% correct refusals.

Results, design decisions and every pipeline parameter: see **[EVAL_REPORT.md](EVAL_REPORT.md)**.

## Architecture

```
Open Terms Archive ─► ingest (quality gate) ─► clean (headings normalised, offsets frozen)
   ─► chunk: semantic (meaning-shift breakpoints), ≤350 tokens ─► Pinecone fpd-dense (llama-text-embed-v2, 1024-d, cosine)

question ─► LangGraph:  retrieve ──► gate ──► generate (OpenRouter free LLM, cited) ─► answer + sources
                          │            └──► refuse ("I couldn't find this in the documents.")
                          └ app filter → dense top-20 → bge-reranker-v2-m3 → top-5 → gate (score < 0.0169 → refuse)
```

| Layer | Tool |
|---|---|
| UI | Streamlit |
| Orchestration | LangGraph (retrieve → gate → generate/refuse), LangChain ChatOpenAI client |
| Vector DB + embeddings + rerank | Pinecone (integrated index, hosted models), free Starter plan |
| LLM | OpenRouter free models (pinned + logged fallbacks) |
| Data | Open Terms Archive, ODC-By |

## Run it

```bash
uv sync                                  # or: pip install -r requirements.txt
cp .env.example .env                     # add PINECONE_API_KEY and OPENROUTER_API_KEY
uv run streamlit run app.py
```

### Rebuild everything from scratch
```bash
uv run python -m fpd.ingest              # download 30 docs (+ quality gate)
uv run python -m fpd.clean               # normalise Markdown, freeze offsets
uv run python -m fpd.build_index         # chunk 4 ways, upload each to its own namespace
uv run python -m fpd.chunk_study         # dense-only chunker comparison
uv run python -m fpd.build_index --sparse C1_struct   # optional keyword index (experiment)
uv run python -m fpd.eval_retrieval finalists          # chunkers under the full pipeline → D_semantic
uv run python -m fpd.eval_retrieval ablation D_semantic
uv run python -m fpd.eval_retrieval latency            # live, caches off
uv run python -m fpd.eval_generation run && uv run python -m fpd.eval_generation judge && uv run python -m fpd.eval_generation report
uv run python -m fpd.report                            # writes EVAL_REPORT.md from eval/*.json
uv run pytest -q                         # offline tests
```

## Project layout
```
fpd/config.py          every tunable number (chunk size, top-k, models, threshold)
fpd/ingest.py          download + quality gate (size, login wall, language)
fpd/clean.py           heading normalisation, link/escape removal
fpd/chunking.py        A fixed · C1 structure · C2 structure+path · D semantic (exact char offsets)
fpd/store.py           Pinecone: indexes, idempotent upserts, cached rerank, embeddings
fpd/retriever.py       app detection, filter, dense/sparse, RRF, rerank, gate, ablation configs
fpd/generator.py       grounded prompt, OpenRouter client, disk cache, fallbacks
fpd/pipeline.py        LangGraph state machine
fpd/metrics.py         chunker-independent span metrics
fpd/chunk_study.py · eval_retrieval.py · eval_generation.py · report.py   experiments + report
eval/golden_set.json   56 questions, verbatim evidence + blind-adjudicated alternates (28 dev / 28 test), frozen
app.py                 Streamlit UI
```

## Free-tier notes
- OpenRouter free models: ~50 requests/day without credits and can be congested upstream → answers are cached on disk; fallbacks are logged; the app shows the retrieved clauses if generation is unavailable.
- Pinecone Starter: rerank requests are limited per month → rerank results are cached by (query, candidates).
- Starter indexes may pause after inactivity; open the app once before a demo.

## Known limitations
- English only. Not legal advice.
- Documents are archive snapshots (date shown per source), not live.
- LinkedIn's archived "Terms" are its business Service Terms (Recruiter, Sales Navigator), not the consumer User Agreement.
- Facebook (archive copy is French) and Airbnb (archive captured a login wall) were excluded by the ingest quality gate and replaced by Telegram and Pinterest.

## Data licence
Policy texts from [Open Terms Archive](https://opentermsarchive.org) (`OpenTermsArchive/contrib-versions`), licensed ODC-By 1.0. The policies themselves remain the property of their respective companies.
