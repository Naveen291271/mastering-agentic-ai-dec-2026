"""Activity: every letter delivered (the local mailbox), every ODR pack, and the full audit trail."""
from __future__ import annotations

import html
from email import policy
from email.parser import BytesParser

import pandas as pd
import streamlit as st
import ui

from duespilot import store
from duespilot.delivery import MAILBOX, resolve

buyers = {b.buyer_id: b for b in store.buyers()}
ui.header("Activity", "Every letter delivered, every ODR pack, and a record of who did what.", eyebrow="Records")
t1, t2, t3 = st.tabs(["Sent letters", "ODR packs", "Audit trail"])

with t1:
    sent = [m for m in store.workflow_messages() if (m["meta"].get("delivered") or {}).get("eml")]
    st.caption(f"{len(sent)} letters delivered to the local mailbox folder `runtime/mailbox/` (double-click any .eml there to open it in Mail).",
               help=str(MAILBOX))
    if not sent:
        ui.empty("inbox", "No letters delivered yet", "Approve a reminder in Approvals and it is delivered here.")
    for m in sorted(sent, key=lambda m: (m["meta"]["delivered"].get("eml", ""), m["sent_on"]), reverse=True):
        d = m["meta"]["delivered"]
        eml = resolve(d.get("eml"))
        b = buyers.get(m["buyer_id"])
        with st.container(border=True, key=f"card-act-{m['id']}"):
            c1, c2 = st.columns([4, 1.4])
            with c1:
                st.markdown(f"**{html.escape(m['subject'] or '')}**")
                st.markdown(ui.queue_pill(m["status"]) + ui.step_pill(m["step"]) +
                            f"<span class='dp-muted'>to {html.escape(b.name if b else '')} · {html.escape(m['to_addr'] or '')} · "
                            f"{ui.d(m['meta'].get('delivered_on') or m['sent_on'])}</span>", unsafe_allow_html=True)
            with c2:
                pdf = resolve(d.get("pdf"))
                if pdf and pdf.exists():
                    st.download_button("Letter PDF", pdf.read_bytes(), icon=":material/download:", file_name=pdf.name, key=f"mp-{m['id']}", width="stretch")
            with st.expander("Open email"):
                if eml and eml.exists():
                    msg = BytesParser(policy=policy.default).parse(eml.open("rb"))
                    st.caption(f"From {msg['From']} → To {msg['To']} · {msg['Date']}")
                    st.download_button(".eml", eml.read_bytes(), icon=":material/download:", file_name=eml.name, key=f"me-{m['id']}")
                st.markdown(ui.letter(store.get_profile().model_dump(mode="json"), b.contact_name if b else "", b.name if b else "",
                                      m["subject"], m["body"], m["sent_on"]), unsafe_allow_html=True)

with t2:
    packs = [m for m in store.workflow_messages() if m["meta"].get("odr_pack")]
    if not packs:
        ui.empty("folder", "No ODR packs yet", "When a buyer ignores a legal notice, DuesPilot prepares the filing pack.")
    for m in packs:
        p = resolve(m["meta"]["odr_pack"])
        b = buyers.get(m["buyer_id"])
        with st.container(border=True, key=f"card-pack-{m['id']}"):
            c1, c2 = st.columns([4, 1.4])
            c1.markdown(f"**{html.escape(b.name if b else m['buyer_id'])}**  \n" + ui.queue_pill(m["status"]) +
                        (f"<span class='dp-muted'>reference {html.escape(m['meta'].get('odr_reference', ''))}</span>" if m["meta"].get("odr_reference") else ""),
                        unsafe_allow_html=True)
            if p and p.exists():
                c2.download_button("Pack (PDF)", p.read_bytes(), icon=":material/download:", file_name=p.name, key=f"op-{m['id']}", width="stretch")

with t3:
    log = store.audit_log(400)
    df = pd.DataFrame([{"When": str(e["ts"])[:19].replace("T", " "), "Who": e["actor"], "What": e["action"].replace("_", " "),
                        "Buyer": buyers[e["buyer_id"]].name if e.get("buyer_id") in buyers else "", "Detail": e.get("detail") or ""} for e in log])
    st.caption("Every approval, edit, delivery, upload and status change is recorded here.")
    st.dataframe(df, hide_index=True, width="stretch", height=520)
