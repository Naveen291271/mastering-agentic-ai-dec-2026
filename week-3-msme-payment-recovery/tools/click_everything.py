"""Click-everything check: every button on every page, then every button inside the dialogs/popovers it opens.

Each click starts from a fresh copy of the demo snapshot, offline (no AI cost). Buttons that are deliberately locked
until the user confirms (e.g. "Sign & issue" needs a tick, "Reset" needs a tick) are reported as skipped.

Run:  uv run python tools/click_everything.py
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["home", "approvals", "followups", "buyers", "law", "invoices", "activity", "settings"]


def main() -> int:
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    tmp = tempfile.mkdtemp(prefix="dp-click-")
    os.environ.update(DUESPILOT_RUNTIME=tmp, DUESPILOT_DB=os.path.join(tmp, "t.db"), DUESPILOT_OFFLINE="1", LANGSMITH_TRACING="false")
    sys.path[:0] = [ROOT, os.path.join(ROOT, "app")]
    from streamlit.testing.v1 import AppTest

    from duespilot import store

    def fresh(page: str) -> AppTest:
        store.reset_demo(seeded=True)
        at = AppTest.from_file(os.path.join(ROOT, "app", "views", f"{page}.py"), default_timeout=90)
        at.run()
        return at

    def find(at: AppTest, key, label):
        return next((b for b in at.button if b.key == key and b.label == label), None)

    clicked, failures, skipped, lines = 0, 0, 0, []

    def click(at: AppTest, btn, where: str) -> bool:
        nonlocal clicked, failures
        clicked += 1
        try:
            btn.click().run()
            ok, msg = not at.exception, ("" if not at.exception else at.exception[0].message[:160])
        except Exception as e:  # noqa: BLE001  (report, don't stop the sweep)
            ok, msg = False, f"{type(e).__name__}: {e}"[:160]
        failures += not ok
        lines.append(f"{'OK  ' if ok else 'FAIL'} {where} {msg}")
        return ok

    for page in PAGES:
        base = fresh(page)
        if base.exception:
            lines.append(f"FAIL {page}: page does not render: {base.exception[0].message[:160]}")
            failures += 1
            continue
        top = [(b.key, b.label, b.disabled) for b in base.button]
        for k1, l1, dis1 in top:
            if dis1:
                skipped += 1
                lines.append(f"SKIP {page:9} {l1!r} (locked until the user confirms)")
                continue
            at = fresh(page)
            if not click(at, find(at, k1, l1), f"{page:9} {l1[:40]!r}"):
                continue
            inner = [(b.key, b.label, b.disabled) for b in at.button if (b.key, b.label) not in {(k, lab) for k, lab, _ in top}]
            for k2, l2, dis2 in inner:
                if dis2:
                    skipped += 1
                    continue
                at2 = fresh(page)
                find(at2, k1, l1).click().run()
                btn = find(at2, k2, l2)
                if btn is not None and not btn.disabled:
                    click(at2, btn, f"{page:9} {l1[:28]!r} → {l2[:40]!r}")
    print("\n".join(lines))
    print(f"\nclicked {clicked} buttons · failures {failures} · locked (skipped) {skipped}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
