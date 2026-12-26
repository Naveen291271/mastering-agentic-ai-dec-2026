"""Follow-ups: every approved follow-up on one board. Click a card to act on it; each action moves it to the next column."""
from __future__ import annotations

import html

import components as cp
import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.money import inr

buyers = {b.buyer_id: b for b in store.buyers()}
wf = store.workflow_messages()
cols_order = ["with_advocate", "sent", "promised", "disputed", "ready_to_file", "filed", "closed"]
by = {k: sorted([m for m in wf if m["status"] == k], key=lambda m: m["sent_on"], reverse=True) for k in cols_order}
open_value = sum(float(m["meta"].get("total_claim", 0)) for k in cols_order[:6] for m in by[k])

ui.header("Follow-ups", "Every approved letter, from the moment it leaves to the moment you are paid. Use the button on a card; it moves to the next column.", eyebrow="After approval")
if msg := st.session_state.pop("flash", None):
    st.success(msg, icon=":material/check_circle:")

if not wf:
    ui.empty("view_kanban", "Nothing in the pipeline yet", "Approve a letter in Approvals and it appears here.")
    ui.link("views/approvals.py", "Go to Approvals →")
    st.stop()

paid_month = sum(float(m["meta"].get("paid_amount", 0)) for m in by["closed"] if (m["meta"].get("outcome_on") or "")[:7] == C.today().isoformat()[:7])
k1, k2, k3 = st.columns(3)
ui.kpi(k1, "Need you now", str(len(by["with_advocate"]) + len(by["ready_to_file"])), "notices to sign off · ODR cases to file", icon="notifications")
ui.kpi(k2, "Being recovered", ui.lakh(open_value), f"{sum(len(by[k]) for k in cols_order[:6])} buyers in follow-up", icon="send")
ui.kpi(k3, "Paid this month", ui.lakh(paid_month), f"{len(by['closed'])} closed after a follow-up", icon="payments")
st.write("")
NOTE = {k: v[4] for k, v in ui.QUEUE_META.items()}
cols = st.columns(len(cols_order), gap="small")
for col, k in zip(cols, cols_order, strict=True):
    label, _icon, _fg, _bg, _nxt, dot = ui.QUEUE_META[k]
    total = sum(float(m["meta"].get("total_claim", 0)) for m in by[k])
    with col:
        st.markdown(f"<div class='dp-col-head' style='--c:{dot}'><span>{label}</span><span class='n'>{len(by[k])}</span></div>"
                    f"<div class='dp-col-sub'>{NOTE[k]}{' · ' + ui.lakh(total) if total else ''}</div>", unsafe_allow_html=True)
        for m in by[k]:
            b = buyers.get(m["buyer_id"])
            when = {"with_advocate": f"Approved {ui.d(m['sent_on'])[:6]}", "ready_to_file": f"Pack ready {ui.d(m['sent_on'])[:6]}",
                    "filed": f"Filed {ui.d(m['meta'].get('filed_on'))[:6]}",
                    "closed": f"Paid {ui.d(m['meta'].get('outcome_on'))[:6]}"}.get(k, f"Sent {ui.d(m['meta'].get('delivered_on') or m['sent_on'])[:6]}")
            extra = {"promised": f"Promised for {ui.d(m['meta'].get('promise_date'))}", "filed": m["meta"].get("odr_reference", ""),
                     "closed": f"Received {inr(m['meta'].get('paid_amount', 0))} of {inr(m['meta'].get('total_claim', 0))}"}.get(k, ui.STEP_META[m["step"]][0])
            with st.container(border=True, key=f"tile-{m['id']}"):
                st.markdown(f"<div class='dp-tile'><div class='row'>{ui.avatar(b.name if b else '?', 30)}<div class='t'>{html.escape(b.name if b else m['buyer_id'])}</div></div>"
                            f"<div class='a'>{inr(m['meta'].get('total_claim', 0))}</div>"
                            f"<div class='m'>{html.escape(extra)}<br>{when}</div></div>", unsafe_allow_html=True)
                cta = {"with_advocate": "Review notice", "sent": "Log reply", "promised": "Log payment", "disputed": "View dispute",
                       "ready_to_file": "File ODR case", "filed": "View case", "closed": "View"}[k]
                if st.button(cta, key=f"open-{m['id']}", width="stretch", type="primary" if k in ("with_advocate", "ready_to_file") else "secondary"):
                    cp.case_dialog(m["id"])
        if not by[k]:
            st.markdown("<div class='dp-muted' style='text-align:center;padding:14px 0'>—</div>", unsafe_allow_html=True)
