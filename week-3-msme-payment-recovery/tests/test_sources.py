"""Every citation can be opened at its exact place in the official file (the source-of-truth drawer)."""
import json

from duespilot import config as C
from duespilot.law import sources as S


def test_every_citation_maps_to_its_official_file_and_place():
    chunks = json.loads((C.LAW_DIR / "chunks.json").read_text())
    for c in chunks:
        d = S.doc_for(c["url"])
        assert d and d["exists"], c["cite"]
        if d["kind"] == "pdf":
            assert S.locate(c["url"], c["text"]), f"{c['cite']}: page not found"
        else:
            before, _, after = S.html_excerpt(c["url"], c["text"])
            assert before or after, f"{c['cite']}: passage not found in the saved page"


def test_cited_pdf_page_renders_with_highlight():
    chunks = json.loads((C.LAW_DIR / "chunks.json").read_text())
    s16 = next(c for c in chunks if c["cite"].endswith("s.16"))
    page = S.locate(s16["url"], s16["text"])
    assert page == 8  # Gazette page 8 carries section 16
    img = S.render_page(s16["url"], page, s16["text"], scale=1.0)
    assert img[:2] == b"\xff\xd8" and len(img) > 20_000  # a real JPEG
    assert 0.3 < S.highlight_position(s16["url"], page, s16["text"], scale=1.0) < 0.9
