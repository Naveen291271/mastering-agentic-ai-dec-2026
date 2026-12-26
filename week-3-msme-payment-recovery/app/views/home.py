"""Home: what needs you today, where the money is, and the two big buttons (upload, run AI)."""
from __future__ import annotations

import html
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

import components as cp
import plotly.graph_objects as go
import streamlit as st
import ui

from duespilot import config as C
from duespilot import store
from duespilot.interest import interest_for_invoice
from duespilot.money import inr
from duespilot.rules import Status, assess

prof = store.get_profile()
today = C.today()
buyers = {b.buyer_id: b for b in store.buyers()}

# ---------- numbers ----------
overdue = interest = recovered = Decimal("0")
buckets: dict[str, Decimal] = defaultdict(Decimal)
per_buyer = defaultdict(lambda: {"overdue": Decimal("0"), "interest": Decimal("0"), "oldest": 0})
for inv in store.invoices():
    a = assess(prof, inv, today)
    recovered += sum((p.amount for p in inv.payments if (p.paid_on.year, p.paid_on.month) == (today.year, today.month)), Decimal("0"))
    if a.status == Status.OVERDUE:
        overdue += a.outstanding
        dd = a.days_overdue
        buckets["0-30" if dd <= 30 else "31-60" if dd <= 60 else "61-90" if dd <= 90 else "91-180" if dd <= 180 else "180+"] += a.outstanding
        pb = per_buyer[inv.buyer_id]
        pb["overdue"] += a.outstanding
        pb["oldest"] = max(pb["oldest"], dd)
    if a.covered and a.chaseable:
        i = interest_for_invoice(inv, a.interest_from, today).interest
        interest += i
        per_buyer[inv.buyer_id]["interest"] += i

pending = cp.pending_cases()
wf = store.workflow_messages()
q = {k: [m for m in wf if m["status"] == k] for k in ui.QUEUE_META}
promises_soon = [m for m in q["promised"] if m["meta"].get("promise_date") and m["meta"]["promise_date"] <= (today + timedelta(days=10)).isoformat()]
in_flight = sum(float(m["meta"].get("total_claim", 0)) for k in ("with_advocate", "sent", "promised", "ready_to_file", "filed") for m in q[k])

# ---------- hero ----------
claim_pending = sum(float(c["payload"]["facts"]["total_claim"]) for c in pending)
first = html.escape((prof.owner_name or "there").split()[0])
st.markdown(f"""<div class="dp-hero"><div class="hi">{today:%A, %d %B %Y} · {html.escape(prof.name)}</div>
<h1>Good morning, {first}</h1>
<div class="lead">DuesPilot's AI checked {len(store.invoices())} invoices against the MSMED Act overnight and drafted
<b>{len(pending)} letters</b> for you. Nothing goes out until you approve it.</div>
<div class="glass"><div class="g"><div class="v">{ui.lakh(claim_pending)}</div><div class="l">ready to recover this week</div></div>
<div class="g"><div class="v">{ui.lakh(interest)}</div><div class="l">legal interest you can claim</div></div>
<div class="g"><div class="v">{ui.lakh(recovered)}</div><div class="l">received in {today:%B}</div></div></div></div>""", unsafe_allow_html=True)
c0, c1, c2, c3 = st.columns([2.2, 1.3, 1, 1])
with c0:
    ui.demo_strip()
if pending and c1.button(f"Review {len(pending)} AI-drafted letters", icon=":material/auto_awesome:", type="primary", width="stretch"):
    ui.go("views/approvals.py")
if c2.button("Upload ledger", icon=":material/upload:", width="stretch"):
    cp.upload_dialog()
run = c3.button("Re-check ledger" if pending else "Run AI follow-ups", icon=":material/refresh:" if pending else ":material/auto_awesome:", type="secondary" if pending else "primary", width="stretch",
                help="Re-check every invoice and let the AI draft this week's letters again")
if msg := st.session_state.pop("flash", None):
    st.success(msg, icon=":material/check_circle:")
if run:
    n = cp.run_prepare(today)
    st.session_state["flash"] = f"{n} letters drafted and checked. Review them here."
    st.session_state.pop("sel", None)
    ui.go("views/approvals.py")

# ---------- needs your attention ----------
st.markdown("#### Needs your attention")
tiles = [
    (str(len(pending)), "Letters to approve", f"{inr(sum(float(c['payload']['facts']['total_claim']) for c in pending))} to recover · AI-drafted",
     "views/approvals.py", "Review letters", "#0F766E", "auto_awesome"),
    (str(len(q["with_advocate"])), "Notices with advocate", "Legal notices waiting for counsel's signature", "views/followups.py", "Review notice",
     "#4338CA", "gavel"),
    (str(len(q["ready_to_file"])), "ODR cases to file", "Pack ready for the MSME ODR portal", "views/followups.py", "File ODR case", "#B42318", "account_balance"),
    (str(len(promises_soon)), "Promises due soon", ", ".join(f"{buyers[m['buyer_id']].name.split()[0]} {ui.d(m['meta']['promise_date'])[:6]}"
                                                         for m in promises_soon) or "None in the next 10 days", "views/followups.py", "See promises", "#B54708", "event"),
]
for col, (n, label, sub, page, cta, _color, icon) in zip(st.columns(4), tiles, strict=True):
    with col, st.container(border=True, key=f"card-attn-{label[:6]}"):
        st.markdown(f"<div class='dp-attn'><div class='top'><div class='n'>{n}</div>"
                    f"<div class='ic{' urgent' if n != '0' and icon != 'event' else ''}'>{ui.icon(icon, 18)}</div></div><div class='l'>{label}</div>"
                    f"<div class='s'>{html.escape(sub)}</div></div>", unsafe_allow_html=True)
        ui.link(page, f"{cta} →")

# ---------- money ----------
st.markdown("#### Your money")
k = st.columns(4)
total_book = float(overdue + recovered) or 1.0
ui.kpi(k[0], "Overdue right now", inr(overdue), f"across {sum(1 for v in per_buyer.values() if v['overdue'] > 0)} buyers", icon="⏳", tone="#DC2626",
       bar=float(overdue) / total_book)
ui.kpi(k[1], "Interest you can claim", inr(interest), "late-payment interest the law allows (s.16)", icon="trending_up",
       bar=float(interest) / max(float(overdue), 1.0) * 5)
ui.kpi(k[2], "Received this month", inr(recovered), f"{float(recovered) / total_book:.0%} of what was due · {today:%B}", icon="payments",
       bar=float(recovered) / total_book)
ui.kpi(k[3], "In active follow-up", inr(in_flight), f"{sum(len(q[x]) for x in ('with_advocate', 'sent', 'promised', 'ready_to_file', 'filed'))} buyers being followed up",
       icon="send", bar=in_flight / max(float(overdue), 1.0))
st.write("")

left, right = st.columns([1.35, 1], gap="large")
with left:
    with st.container(border=True, key="card-home-1"):
        st.markdown("**Overdue by age**")
        order = ["0-30", "31-60", "61-90", "91-180", "180+"]
        colors = ["#CCFBF1", "#5EEAD4", "#14B8A6", "#0F766E", "#B42318"]
        top_val = max([float(buckets[x]) for x in order] + [1.0])
        step_l = max(1, int(top_val / 1e5 / 4)) * 1e5
        ticks = [i * step_l for i in range(int(top_val / step_l) + 2)]
        fig = go.Figure(go.Bar(x=[f"{x} days" for x in order], y=[float(buckets[x]) for x in order], marker_color=colors,
                               text=[inr(buckets[x]) if buckets[x] else "" for x in order], textposition="outside",
                               hovertemplate="%{x}: ₹%{y:,.0f}<extra></extra>", marker_line_width=0))
        fig.update_layout(height=270, margin=dict(l=4, r=4, t=14, b=4), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#98A2B3" if ui.is_dark() else "#475467"), showlegend=False,
                          yaxis=dict(showgrid=True, gridcolor="#1F2937" if ui.is_dark() else "#F2F4F7", tickvals=ticks, ticktext=[f"₹{t / 1e5:.0f}L" for t in ticks]),
                          bargap=0.35)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
with right:
    with st.container(border=True, key="card-home-2"):
        st.markdown("**Biggest overdue buyers**")
        top = sorted(per_buyer.items(), key=lambda kv: -(kv[1]["overdue"] + kv[1]["interest"]))[:6]
        stage = {}
        for m in sorted(wf, key=lambda m: m["sent_on"]):
            stage[m["buyer_id"]] = m["status"]
        for c in (store.cases(store.latest_cycle()["cycle_id"]) if store.latest_cycle() else []):
            if c["status"] == "pending_approval":
                stage[c["buyer_id"]] = "draft"
            elif c["status"] == "hold" and c["buyer_id"] not in stage:
                stage[c["buyer_id"]] = "hold"
        for bid, v in top:
            if v["overdue"] == 0:
                continue
            bb = buyers[bid]
            st_ = stage.get(bid)
            tag = (ui.pill("Letter to approve", *ui.TEAL[:2]) if st_ == "draft" else
                   ui.pill("On hold this week") if st_ == "hold" else ui.queue_pill(st_) if st_ else "")
            st.markdown(f"<div class='dp-feed' style='display:flex;align-items:center;gap:12px'>{ui.avatar(bb.name, 34)}<div><b>{html.escape(bb.name)}</b><br>"
                        f"<span class='w'>{inr(v['overdue'])} overdue · {inr(v['interest'])} interest · oldest {v['oldest']} days</span> {tag}</div></div>",
                        unsafe_allow_html=True)

st.markdown("#### Recent activity")
with st.container(border=True, key="card-home-3"):
    ev = []
    for m in wf:
        nm = buyers[m["buyer_id"]].name if m["buyer_id"] in buyers else m["buyer_id"]
        step = ui.STEP_META[m["step"]][0]
        step = step if step.startswith("ODR") else step.lower()
        ev.append((m["sent_on"], 2, f"{ui.icon('check')} You approved {'an' if step[:1].lower() in 'aeiou' else 'a'} {step} for <b>{html.escape(nm)}</b>"))
        if (m["meta"].get("delivered") or {}).get("eml"):
            ev.append((m["meta"].get("delivered_on") or m["sent_on"], 3, f"{ui.icon('send')} Delivered by email to {html.escape(m['to_addr'] or nm)}"))
        if m["status"] == "with_advocate":
            ev.append((m["sent_on"], 3, f"{ui.icon('gavel')} Notice for <b>{html.escape(nm)}</b> sent to your advocate"))
        if m["meta"].get("filed_on"):
            ev.append((m["meta"]["filed_on"], 4, f"{ui.icon('account_balance')} ODR case filed for <b>{html.escape(nm)}</b> · {html.escape(m['meta'].get('odr_reference', ''))}"))
    for r in store.replies():
        if r["on_date"] < "2026-12-01":
            continue
        nm = buyers[r["buyer_id"]].name if r["buyer_id"] in buyers else r["buyer_id"]
        icon = ui.icon({"paid": "payments", "part_paid": "payments", "promise": "event", "dispute": "report"}.get(r["kind"], "chat"))
        ev.append((r["on_date"], 5, f"{icon} <b>{html.escape(nm)}</b>: {html.escape(r['text'] or r['kind'])}"))
    if pending:
        ev.append((today.isoformat(), 6, f"{ui.icon('auto_awesome')} DuesPilot AI drafted <b>{len(pending)} letters</b> for your approval"))
    for when, _, text in sorted(ev, key=lambda e: (e[0], e[1]), reverse=True)[:8]:
        st.markdown(f"<div class='dp-feed'><span class='w'>{ui.d(when)}</span> · {text}</div>", unsafe_allow_html=True)
    if not ev:
        st.caption("Nothing yet.")
