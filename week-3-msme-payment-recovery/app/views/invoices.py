"""Invoices: every bill with its legal status, due date, and interest, and the reason in plain words."""
from __future__ import annotations

import components as cp
import pandas as pd
import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.interest import interest_for_invoice
from duespilot.money import inr
from duespilot.rules import assess

h1, h2 = st.columns([3, 1], vertical_alignment="bottom")
with h1:
    ui.header("Invoices", "Every bill checked against the MSMED Act: protected or not, when it was due, and the interest built up.", eyebrow="Ledger")
with h2:
    if st.button("Upload this week's ledger", icon=":material/upload:", type="primary", width="stretch"):
        cp.upload_dialog()
prof = store.get_profile()
buyers = {b.buyer_id: b for b in store.buyers()}
today = C.today()

rows = []
for inv in store.invoices():
    a = assess(prof, inv, today)
    i = interest_for_invoice(inv, a.interest_from, today) if (a.covered and a.chaseable) else None
    rows.append({"Invoice": inv.invoice_no, "Buyer": buyers[inv.buyer_id].name, "Date": inv.invoice_date, "Amount": float(inv.amount),
                 "Outstanding": float(a.outstanding), "Due": a.due_date, "Days late": a.days_overdue,
                 "Status": ui.STATUS_STYLE[a.status.value][0], "Law": ui.COVERAGE_STYLE[a.coverage.value][0],
                 "Interest": float(i.interest) if i else 0.0, "_a": a, "_i": i, "_inv": inv})
df = pd.DataFrame(rows)

f1, f2, f3 = st.columns([1.2, 1.2, 1.6])
status_f = f1.multiselect("Status", sorted(df["Status"].unique()), default=[s for s in df["Status"].unique() if s != "Paid on time"])
buyer_f = f2.multiselect("Buyer", sorted(df["Buyer"].unique()))
q = f3.text_input("Search invoice number", placeholder="e.g. SLP/26-27/0401")
view = df[df["Status"].isin(status_f)] if status_f else df
if buyer_f:
    view = view[view["Buyer"].isin(buyer_f)]
if q:
    view = view[view["Invoice"].str.contains(q, case=False)]

c1, c2, c3 = st.columns(3)
ui.kpi(c1, "Invoices shown", str(len(view)), f"of {len(df)}", icon="receipt_long")
ui.kpi(c2, "Outstanding", inr(view["Outstanding"].sum()), "incl. invoices not yet due", icon="⏳", tone="#DC2626")
ui.kpi(c3, "Statutory interest", inr(view["Interest"].sum()), "covered invoices only", icon="trending_up")
st.write("")
show = view.drop(columns=["_a", "_i", "_inv"]).sort_values(["Days late"], ascending=False).copy()
for col in ("Amount", "Outstanding", "Interest"):  # Indian grouping (₹2,19,480), which Streamlit's number format can't do
    show[col] = show[col].map(lambda v: inr(v) if v else "-")
st.dataframe(show, hide_index=True, width="stretch", height=420,
             column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY"), "Due": st.column_config.DateColumn(format="DD MMM YYYY")})

st.markdown("#### Explain one invoice")
pick = st.selectbox("Invoice", view["Invoice"].tolist() or df["Invoice"].tolist())
r = df[df["Invoice"] == pick].iloc[0]
a, i, inv = r["_a"], r["_i"], r["_inv"]
with st.container(border=True, key="card-invoices-1"):
    st.markdown(ui.status_badge(a.status.value) + ui.coverage_badge(a.coverage.value) +
                "".join(ui.pill(fl.replace("_", " ")) for fl in a.flags), unsafe_allow_html=True)
    st.markdown(f"**{inv.invoice_no}** · {buyers[inv.buyer_id].name} · {inv.description}")
    st.write(f"**Protection:** {a.coverage_reason}")
    st.write(f"**Acceptance:** {a.acceptance_basis}")
    if a.due_date:
        rule = "agreed in writing" if inv.written_agreement else "no written agreement → 15 days (s.15)"
        cap = " (contract said more than 45 days; capped at 45 by s.15)" if "terms_capped_45" in a.flags else ""
        st.write(f"**Due date:** credit period {a.credit_days_applied} days ({rule}){cap} → due **{a.due_date:%d %b %Y}**.")
    st.write(f"**Outstanding:** billed {inr(inv.amount)} − credit note {inr(inv.credit_note_amount)} − paid {inr(a.paid_total)} = outstanding **{inr(a.outstanding)}**.")
    if i and i.periods:
        st.write(f"**Interest:** statutory interest to {today:%d %b %Y}: **{inr(i.interest, paise=True)}**. {i.note}")
        st.dataframe(pd.DataFrame([{"From": p.start, "To (excl.)": p.end, "Days": p.days, "Base": inr(p.base, paise=True),
                                    "Rate p.a.": f"{p.annual_rate_pct}%", "Interest": inr(p.interest, paise=True)} for p in i.periods]),
                     hide_index=True, width="stretch")
