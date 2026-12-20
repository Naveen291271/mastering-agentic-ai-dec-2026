# Demo video script (≤ 5 min, Loom)

Before recording: `uv run streamlit run app.py` → open http://localhost:8502. Have the project guide open in a second tab. Ask each question once beforehand so answers come from the cache (no API calls, no waiting).

| Time | Show | Say (short) |
|---|---|---|
| 0:00–0:30 | App home screen | "Nobody reads the fine print. Fine Print Decoder answers questions about the Terms and Privacy Policies of 15 apps, quotes the clause, and says 'not found' instead of guessing." |
| 0:30–1:30 | Ask **"Can Instagram use my photos in ads?"** → open Sources | "It found Instagram's clauses, and every sentence cites one. Sources show the exact text and the date the policy last changed." |
| 1:30–2:15 | Ask **"What does Uber do with my data?"** | "Uber isn't in my collection, so it refuses and lists the apps it covers. It never calls the model, so no hallucination." |
| 2:15–3:00 | Ask a compare question: **"Do Reddit and LinkedIn use my data to train AI?"** | "For comparisons it searches each app separately and answers one line per app." |
| 3:00–4:00 | Project guide: moving pipeline, chapter 4 chunking study, chapter 6 v1 vs v2 | "Documents from Open Terms Archive, cleaned, cut by meaning shifts, stored in Pinecone. A reranker keeps the best 5 and a tuned gate decides answer or refuse, wired with LangGraph. On a frozen 56-question test set, v2's gate stops 67% of trick questions before the model is even called, every answer is cited, and faithfulness is 94%." |
| 4:00–4:45 | Project guide: 7.3 self-review log | "I built it with Claude Code as builder and reviewer: two reviewer agents found 27 issues, including test-set leakage, and every fix is logged." |
| 4:45–5:00 | App again | "Everything runs on free tiers: Pinecone Starter and free OpenRouter models. Code is on GitHub. Thanks!" |

Tips: keep the browser zoomed to 125%; close other tabs; if a live answer is slow, say "free models can be busy" and cut to the next question.
