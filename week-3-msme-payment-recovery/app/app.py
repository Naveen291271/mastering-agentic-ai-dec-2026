"""DuesPilot: Streamlit entry point. Run:  uv run streamlit run app/app.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="DuesPilot: get paid on time", page_icon=":material/receipt_long:", layout="wide", initial_sidebar_state="expanded")

import components as cp  # noqa: E402
import ui  # noqa: E402

ui.setup()
n = len(cp.pending_cases())
pages = {
    "Workspace": [
        st.Page("views/home.py", title="Home", icon=":material/home:", default=True),
        st.Page("views/approvals.py", title=f"Approvals · {n}" if n else "Approvals", icon=":material/inbox:"),
        st.Page("views/followups.py", title="Follow-ups", icon=":material/view_kanban:"),
        st.Page("views/buyers.py", title="Buyers", icon=":material/storefront:"),
        st.Page("views/law.py", title="Ask the law", icon=":material/gavel:"),
    ],
    "Records": [
        st.Page("views/invoices.py", title="Invoices", icon=":material/receipt_long:"),
        st.Page("views/activity.py", title="Activity", icon=":material/history:"),
        st.Page("views/settings.py", title="Settings", icon=":material/settings:"),
    ],
}
st.logo(str(Path(__file__).parent / ("logo_dark.svg" if ui.is_dark() else "logo.svg")), size="large")
nav = st.navigation(pages, position="sidebar")
ui.topbar(nav.url_path, cp.notifications())
nav.run()
