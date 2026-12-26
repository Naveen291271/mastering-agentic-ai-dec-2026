"""Settings: business profile (drives eligibility), ledger upload with validation, demo reset, costs."""
from __future__ import annotations

import os

import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.llm import spend_summary
from duespilot.models import Activity, BusinessProfile, Category

ui.header("Settings", "Your business profile, AI and system status, and the demo workspace.", eyebrow="Workspace")
prof = store.get_profile()
if prof is None:  # fresh install: start from a blank profile instead of crashing
    from datetime import date as _date

    prof = BusinessProfile(name="", udyam_number="", category=Category.small, activity=Activity.manufacturing,
                           udyam_registered_on=_date(2024, 1, 1), city="", state="")
    st.info("Set up your business profile first. Eligibility depends on it.")
t1, t3 = st.tabs(["Business profile", "AI, system & demo"])
with t1:
    st.caption("Eligibility depends on these: only micro/small manufacturers and service providers are protected, and only for "
               "supplies after the Udyam registration date.")
    with st.form("profile"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Business name", prof.name)
        udyam = c2.text_input("Udyam number", prof.udyam_number)
        cat = c1.selectbox("Category", [c.value for c in Category], index=[c.value for c in Category].index(prof.category.value))
        act = c2.selectbox("Activity", [a.value for a in Activity], index=[a.value for a in Activity].index(prof.activity.value))
        reg = c1.date_input("Udyam registered on", prof.udyam_registered_on, format="DD/MM/YYYY")
        owner = c2.text_input("Owner name (for sign-off)", prof.owner_name)
        phone = c1.text_input("Phone", prof.phone)
        email = c2.text_input("Email", prof.email)
        if st.form_submit_button("Save profile", type="primary"):
            store.save_profile(BusinessProfile(**{**prof.model_dump(), "name": name, "udyam_number": udyam, "category": cat,
                                                  "activity": act, "udyam_registered_on": reg, "owner_name": owner, "phone": phone, "email": email}))
            store.audit("owner", "save_profile")
            st.toast("Profile saved")
with t3:
    ss = spend_summary()
    st.metric("AI spend so far (course credit)", f"${sum(v['usd'] for v in ss.values()):.4f}", help=f"Budget stop at ${C.BUDGET_STOP_USD}")
    st.write(f"Primary model: `{C.PRIMARY_MODEL}` · fallbacks: {', '.join(f'`{m}`' for m in C.FALLBACK_MODELS)}")
    st.write(f"Tracing (LangSmith): **{'on' if os.getenv('LANGSMITH_TRACING') == 'true' else 'off'}** · project `{os.getenv('LANGSMITH_PROJECT', '-')}`")
    st.write(f"Today (fixed for the demo): **{C.today():%d %b %Y}**")
    st.divider()
    st.markdown("**Reset the demo workspace.** *Work in progress* restores the business mid-week: AI letters waiting for approval and "
                "buyers in every pipeline stage (instant, no AI calls). *Fresh start* loads only the ledger, so you can run the AI yourself.")
    mode = st.radio("Start from", ["Work in progress (recommended)", "Fresh start (ledger only)"], horizontal=True, key="reset_mode")
    sure = st.checkbox("Yes, replace the current data (a backup is kept as duespilot.bak.db)", key="confirm_reset")
    if st.button("Reset demo workspace", type="secondary", disabled=not sure):
        seeded = mode.startswith("Work")
        st.session_state.clear()
        r = store.reset_demo(seeded=seeded)
        st.toast(f"Demo reset: {r['buyers']} buyers, {r['invoices']} invoices")
        st.rerun()
