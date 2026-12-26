"""Buyers: every customer at a glance, then one buyer's full story: dues, timeline, contact and what DuesPilot remembers."""
from __future__ import annotations

import html
from datetime import date

import pandas as pd
import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.agent.planner import buyer_facts
from duespilot.money import inr

ui.header("Buyers", "Who owes what, where each buyer is in the follow-up process, and everything DuesPilot remembers about them.", eyebrow="Who owes you")
prof = store.get_profile()
today = C.today()
bs = store.buyers()
stage: dict[str, str] = {}
for m in sorted(store.workflow_messages(), key=lambda m: m["sent_on"]):
    stage[m["buyer_id"]] = ui.QUEUE_META[m["status"]][0] if m["status"] in ui.QUEUE_META else m["status"]
cyc = store.latest_cycle()
for c in store.cases(cyc["cycle_id"]) if cyc else []:
    if c["status"] == "pending_approval":
        stage[c["buyer_id"]] = "Letter to approve"
    elif c["status"] == "hold" and c["buyer_id"] not in stage:
        stage[c["buyer_id"]] = "On hold this week"

facts = {b.buyer_id: buyer_facts(prof, b, store.invoices(b.buyer_id), today) for b in bs}
rows = [{"Buyer": b.name + (" · key buyer" if b.relationship.value == "strategic" else ""), "City": b.city,
         "Overdue": float(facts[b.buyer_id]["principal_overdue"]), "Interest": float(facts[b.buyer_id]["interest_due"]),
         "Oldest (days)": facts[b.buyer_id]["max_days_overdue"], "Last step": ui.STEP_META[facts[b.buyer_id]["last_step"]][0],
         "Now": stage.get(b.buyer_id, "Up to date" if not facts[b.buyer_id]["principal_overdue"] else "No action yet"), "_id": b.buyer_id} for b in bs]
df = pd.DataFrame(rows).sort_values(["Overdue", "Interest"], ascending=False).reset_index(drop=True)
show = df.drop(columns=["_id"]).copy()
for col in ("Overdue", "Interest"):
    show[col] = show[col].map(lambda v: inr(v) if v else "-")
st.caption("Select a buyer to see the details below ↓")
ev = st.dataframe(show, hide_index=True, width="stretch", height=353, on_select="rerun", selection_mode="single-row", key="buyer_table")
sel_rows = ev.selection.rows if ev and getattr(ev, "selection", None) else []
bid = df.iloc[sel_rows[0]]["_id"] if sel_rows else df.iloc[0]["_id"]
b = store.buyer(bid)
f = facts[bid]

st.markdown(f"### {html.escape(b.name)}" + ("  \n" + ui.pill("Key buyer", *ui.TEAL[:2]) if b.relationship.value == "strategic" else ""),
            unsafe_allow_html=True)
c1, c2, c3, c4 = st.columns(4)
ui.kpi(c1, "Overdue", inr(f["principal_overdue"]), f"{len([x for x in f['chase'] if x['status'] == 'overdue'])} invoice(s)", icon="⏳", tone="#DC2626")
ui.kpi(c2, "Statutory interest", inr(f["interest_due"]), "s.16 compound, monthly rests", icon="trending_up")
ui.kpi(c3, "Last step", ui.STEP_META[f["last_step"]][0], ui.d(f["last_step_on"]), icon="send")
ui.kpi(c4, "Promise to pay", ui.d(f["promise_date"]) if f["promise_date"] else "—", stage.get(bid, "") or "No promise yet", icon="event")
st.write("")

left, right = st.columns([1.5, 1], gap="large")
with left:
    with st.container(border=True, key="card-buyers-1"):
        st.markdown("**Timeline**")
        events = [(m["sent_on"], "send", f"{ui.STEP_META[m['step']][0]} · {ui.QUEUE_META.get(m['status'], (m['status'].replace('_', ' '),))[0]}"
                   + (f": {m['subject']}" if m["subject"] else "")) for m in store.messages(bid)]
        events += [(r["on_date"], "chat", f"Buyer {r['kind'].replace('_', ' ')}" + (f" (promised {ui.d(r['promise_date'])})" if r["promise_date"] else "")
                    + f": {r['text']}") for r in store.replies(bid)]
        if not events:
            st.caption("No follow-ups yet.")
        for when, icon, text in sorted(events, reverse=True):
            st.markdown(f"<div class='dp-feed'><span class='w'>{ui.d(when)}</span> {ui.icon(icon)} {html.escape(text)}</div>", unsafe_allow_html=True)
with right:
    with st.container(border=True, key="card-buyers-2"):
        st.markdown("**Contact**")
        st.markdown(f"{html.escape(b.contact_name)}, {html.escape(b.contact_role)}  \nEmail: {b.email}  \nFinance: {b.finance_email or '-'}  \n"
                    f"Phone: {b.phone or '-'}  \n{html.escape(b.city)} · {html.escape(b.segment)}")
        if b.relationship.value == "strategic":
            st.markdown("**Key buyer:** DuesPilot keeps follow-ups gentle (firm reminder at most).")
            ov = st.toggle("Allow full escalation for this buyer", value=store.override_strategic(bid))
            if ov != store.override_strategic(bid):
                store.set_override_strategic(bid, ov)
                st.toast("Saved. It applies from the next weekly run.")
    with st.container(border=True, key="card-buyers-3"):
        st.markdown("**Log a call or reply**")
        with st.form(f"reply-{bid}", clear_on_submit=True):
            kind = st.radio("What did the buyer say?", ["promise", "dispute", "note"], horizontal=True,
                            format_func={"promise": "Promised a date", "dispute": "Disputes", "note": "Other note"}.get)
            pdate = st.date_input("Promised payment date (if any)", today, min_value=date(2026, 1, 1), format="DD/MM/YYYY")
            text = st.text_input("Notes", placeholder="e.g. Ramesh said the MD will approve on Friday")
            if st.form_submit_button("Save", type="primary"):
                store.add_reply(bid, today, kind, text, pdate if kind == "promise" else None)
                st.toast("Saved. DuesPilot uses this in the next weekly run.")
                st.rerun()
        st.caption("To record a payment, open the buyer's card on Follow-ups.")
