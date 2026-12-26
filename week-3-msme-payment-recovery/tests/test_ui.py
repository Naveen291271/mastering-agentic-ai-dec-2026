"""UI smoke tests: every page renders without an exception (Streamlit AppTest, offline, no AI calls)."""
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
PAGES = ["home", "approvals", "followups", "buyers", "invoices", "law", "activity", "settings"]


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(demo, page):
    at = AppTest.from_file(str(APP / "views" / f"{page}.py"), default_timeout=60)
    at.run()
    assert not at.exception, f"{page}: {at.exception}"


def test_full_cycle_from_ui(demo):
    """Home: click 'Run AI follow-ups' → Approvals shows AI drafts → approve one → it lands on Follow-ups."""
    at = AppTest.from_file(str(APP / "views" / "home.py"), default_timeout=120)
    at.run()
    btn = next(b for b in at.button if "Run AI follow-ups" in b.label)
    btn.click().run()
    assert not at.exception
    q = AppTest.from_file(str(APP / "views" / "approvals.py"), default_timeout=60)
    q.run()
    assert not q.exception
    before = len(demo.workflow_messages())
    approve = next(b for b in q.button if b.label.startswith("Approve"))
    approve.click().run()
    confirm = [b for b in q.button if b.label == "Yes, approve"]  # legal steps ask once
    if confirm:
        confirm[0].click().run()
    assert not q.exception
    assert len(demo.workflow_messages()) == before + 1
    p = AppTest.from_file(str(APP / "views" / "followups.py"), default_timeout=60)
    p.run()
    assert not p.exception and any(b.label in ("Log reply", "Review notice", "File ODR case", "View") for b in p.button)


def test_seeded_workspace_has_every_scenario():
    """The demo snapshot opens mid-week: AI letters waiting and every pipeline queue populated (instant, no AI calls)."""
    from duespilot import store

    store.reset_demo(seeded=True)
    try:
        cyc = store.latest_cycle()
        pending = store.cases(cyc["cycle_id"], "pending_approval")
        assert len(pending) >= 8
        assert {1, 2, 3, 4, 5} <= {int(c["step"]) for c in pending}
        assert all(c["payload"]["critic"]["passed"] for c in pending)
        for q in store.QUEUES:
            assert store.workflow_messages(q), f"no demo item in queue {q}"
        for page in PAGES:
            at = AppTest.from_file(str(APP / "views" / f"{page}.py"), default_timeout=60)
            at.run()
            assert not at.exception, f"{page}: {at.exception}"
    finally:
        store.reset_demo()


def test_ask_the_law_answers_with_openable_sources(demo):
    """Ask a suggested question (offline fallback) → the answer lists sources, each with a 'View source' button."""
    at = AppTest.from_file(str(APP / "views" / "law.py"), default_timeout=60)
    at.run()
    next(b for b in at.button if "deemed accepted" in b.label).click().run()
    assert not at.exception
    assert any(b.label.startswith("View source") for b in at.button)
