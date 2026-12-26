"""Approvals: the owner's inbox. Every AI-drafted letter waits here; one click approves it and routes it to the right place."""
from __future__ import annotations

import html
import re

import components as cp
import pandas as pd
import streamlit as st
import ui

from duespilot import store
from duespilot.agent.graph import is_paused, resume_case, start_case
from duespilot.money import inr

cyc = store.latest_cycle()
pending = cp.pending_cases()
all_cases = store.cases(cyc["cycle_id"]) if cyc else []
holds = [c for c in all_cases if c["status"] == "hold"]
errors = [c for c in all_cases if c["status"] in ("error", "queued")]
done = [c for c in all_cases if c["status"] in ("approved", "skipped")]

ui.header("Approvals", f"{len(pending)} AI-drafted letters waiting · {inr(sum(float(c['payload']['facts']['total_claim']) for c in pending))} "
          f"to recover · nothing leaves without your approval", eyebrow="This week")
if msg := st.session_state.pop("flash", None):
    st.success(msg, icon=":material/check_circle:")

if not pending:
    ui.empty("task_alt", "You're all caught up", f"{len(done)} letters handled this week. Replies and next steps are on Follow-ups.")
    c1, c2, c3 = st.columns([1, 1, 1])
    with c2:
        ui.link("views/followups.py", "Open Follow-ups →", ":material/view_kanban:")
    if errors:
        st.write("")
for c in errors:
    b = c["payload"]["facts"]["buyer"]
    with st.container(border=True, key=f"card-err-{c['case_id']}"):
        e1, e2 = st.columns([4, 1])
        e1.markdown(f"**{html.escape(b['name'])}**: the AI run failed ({html.escape(str(c['payload'].get('error', 'not processed')))[:120]}).")
        if e2.button("Retry", key=f"rt-{c['case_id']}", width="stretch"):
            with st.spinner("Retrying…"):
                if is_paused(c["case_id"]):
                    resume_case(c["case_id"], {"action": "regenerate", "feedback": "Retry after an error."})
                else:
                    start_case(c["payload"])
            st.rerun()
if not pending:
    st.stop()

ids = [c["case_id"] for c in pending]
by_id = {c["case_id"]: c for c in pending}
if "_next_sel" in st.session_state:  # set by an action on the previous run (a widget's key can't change after it is drawn)
    st.session_state["sel"] = st.session_state.pop("_next_sel")
if st.session_state.get("sel") not in ids:
    st.session_state["sel"] = ids[0]

left, right = st.columns([0.95, 2.4], gap="large")

with left:
    st.markdown("<div class='dp-muted' style='margin-bottom:6px'>Sorted: most serious step first</div>", unsafe_allow_html=True)

    def label(cid: str) -> str:
        c = by_id[cid]
        f = c["payload"]["facts"]
        star = "  ·  key buyer" if f["buyer"]["relationship"] == "strategic" else ""
        return f"{f['buyer']['name']}{star}"

    def caption(cid: str) -> str:
        c = by_id[cid]
        f = c["payload"]["facts"]
        return f"{ui.STEP_META[int(c['step'])][0]} · {ui.lakh(f['total_claim'])} · {f['max_days_overdue']}d late"

    with st.container(key="inbox"):
        st.radio("Letters", ids, key="sel", format_func=label, captions=[caption(i) for i in ids], label_visibility="collapsed")
    if holds:
        with st.expander(f"On hold this week ({len(holds)})"):
            for c in holds:
                f, dcs = c["payload"]["facts"], c["payload"]["decision"]
                st.markdown(f"**{html.escape(f['buyer']['name'])}**  \n<span class='dp-muted'>{html.escape(dcs.get('recommended_label', ''))}</span>",
                            unsafe_allow_html=True)
    if done:
        st.caption(f"{len(done)} handled this week")

c = by_id[st.session_state["sel"]]
cid = c["case_id"]
p = c["payload"]
f, s, dr, crit = p["facts"], p.get("strategy") or {}, p.get("draft") or {}, p.get("critic") or {}
b = f["buyer"]
step = int(s.get("step", c["step"] or 1))
prof = p.get("profile") or store.get_profile().model_dump(mode="json")
nxt = ids[(ids.index(cid) + 1) % len(ids)] if len(ids) > 1 else None


def act(decision: dict, msg: str) -> None:
    with st.spinner("DuesPilot AI is rewriting the letter…" if decision["action"] == "regenerate" else "Routing…"):
        out = resume_case(cid, decision)
    res = out.get("result") or {}
    q = res.get("queue")
    if decision["action"] in ("approve", "edit") and not q:  # an edit that failed the checks comes back for fixing
        st.session_state["flash"] = None
        st.session_state[f"edit-{cid}"] = True
        st.rerun()
    st.session_state["flash"] = f"{msg}. {cp.ROUTED_TOAST.get(q, '')}".strip()
    st.toast(st.session_state["flash"], icon=":material/check_circle:")
    if decision["action"] in ("approve", "edit", "skip") and nxt:
        st.session_state["_next_sel"] = nxt
    st.session_state.pop(f"edit-{cid}", None)
    st.rerun()


with right:
    h1, h2 = st.columns([3, 1.3])
    with h1:
        st.markdown(f"<div class='dp-who'>{ui.avatar(b['name'], 52)}<div><h2 style='margin:0;font-size:1.5rem;line-height:1.25'>{html.escape(b['name'])}"
                    f"</h2><div class='dp-muted'>{ui.pill('Key buyer', *ui.TEAL[:2]) if b['relationship'] == 'strategic' else ''}{html.escape(b['contact_name'])}, "
                    f"{html.escape(b['contact_role'])} · {html.escape(b['segment'])} · {html.escape(b['city'])}</div></div></div>", unsafe_allow_html=True)
        st.markdown(ui.stepper(step), unsafe_allow_html=True)
    with h2:
        st.markdown(f"<div style='text-align:right'><div class='dp-muted'>To recover</div><div style='font-size:1.6rem;font-weight:750'>"
                    f"{inr(f['total_claim'])}</div><div class='dp-muted'>{inr(f['principal_overdue'])} dues + {inr(f['interest_due'])} interest</div></div>",
                    unsafe_allow_html=True)

    st.markdown(f"<div style='margin:10px 0 6px'>{ui.ai_badge(dr.get('by'))}{ui.check_chips(crit)}</div>", unsafe_allow_html=True)
    why = s.get("rationale") or " ".join(p["decision"]["reasons"][:2])
    tip = f"<br><b>Tip:</b> {html.escape(s['owner_tip'])}" if s.get("owner_tip") else ""
    caps = "".join(f"<br>{ui.icon('verified_user', 15)} {html.escape(x)}" for x in p["decision"].get("caps", []))
    st.markdown(f"<div class='dp-why'><b>Why this step:</b> {html.escape(why)}{tip}{caps}</div>", unsafe_allow_html=True)
    if f.get("time_barred_risk"):
        st.warning("Some invoices are more than 3 years past due and may be time-barred. Check with your advocate before claiming them.", icon="⏳")
    for w in crit.get("warnings", []):
        st.caption(f"Note: {w}")
    if crit.get("after_owner_edit") and not crit.get("passed"):
        st.error("Your edit didn't pass the safety checks, so it wasn't saved: " + "; ".join(crit.get("issues", [])), icon=":material/error:")

    editing = st.session_state.get(f"edit-{cid}", False)
    to = (b.get("finance_email") or b["email"]) if step == 3 else b["email"]
    if editing:
        subj = st.text_input("Subject", dr.get("subject", ""), key=f"subj-{cid}")
        body = st.text_area("Letter", dr.get("body", ""), height=420, key=f"body-{cid}")
        e1, e2, _ = st.columns([1.4, 1, 2])
        if e1.button("Approve with my edits", icon=":material/check:", type="primary", width="stretch", key=f"ae-{cid}"):
            act({"action": "edit", "subject": subj, "body": body}, f"Approved your edited letter to {b['name']}")
        if e2.button("Cancel", width="stretch", key=f"ce-{cid}"):
            st.session_state.pop(f"edit-{cid}", None)
            st.rerun()
        st.caption("Your edit is re-checked (amounts, invoice numbers, law, tone) before it is saved.")
    else:
        st.markdown(f"<div class='dp-route' style='margin:10px 0'>{cp.route_text(step, b)}</div>", unsafe_allow_html=True)
        approve_label = {4: "Approve → send to advocate", 5: "Approve → build ODR pack"}.get(step, "Approve & send")
        a1, a2, a3, a4 = st.columns([1.5, 0.8, 1.25, 0.8])
        if a1.button(approve_label, icon=":material/check:", type="primary", width="stretch", key=f"ap1-{cid}"):
            if step >= 4:  # a legal step: ask once before it goes ahead
                st.session_state[f"confirm-{cid}"] = True
                st.rerun()
            act({"action": "approve"}, f"Approved: {b['name']}")
        if a2.button("Edit", icon=":material/edit:", width="stretch", key=f"ed-{cid}"):
            st.session_state[f"edit-{cid}"] = True
            st.rerun()
        with a3.popover("Rewrite with AI", icon=":material/auto_awesome:", width="stretch"):
            st.caption("One click. Amounts, invoices and law stay locked; the AI only changes the wording.")
            quick = {"Shorter": "Make it shorter and clearer.", "Warmer": "Make the tone warmer, keep every amount.",
                     "Firmer": "Make the tone firmer within this step.", "Mention our call": "Mention our recent phone call.",
                     "Offer a payment plan": "Offer to agree a short payment plan."}
            q1, q2 = st.columns(2)
            for k, (lbl, ask) in enumerate(quick.items()):
                if (q1 if k % 2 == 0 else q2).button(lbl, key=f"q{k}-{cid}", width="stretch"):
                    act({"action": "regenerate", "feedback": ask}, f"New AI draft for {b['name']} ({lbl.lower()})")
            with st.form(f"fbf-{cid}", border=False):
                fb = st.text_input("Or tell the AI what to change", placeholder="e.g. mention the 2 Dec call with Priya", key=f"fb-{cid}")
                if st.form_submit_button("Rewrite", icon=":material/auto_awesome:", type="primary", width="stretch") and fb:
                    act({"action": "regenerate", "feedback": fb}, f"New AI draft for {b['name']}")
        if a4.button("Skip", width="stretch", key=f"sk-{cid}", help="Don't send anything to this buyer this week"):
            act({"action": "skip"}, f"Skipped {b['name']} this week")
        if st.session_state.get(f"confirm-{cid}"):
            with st.container(border=True, key=f"card-confirm-{cid}"):
                st.markdown(f"<div class='dp-route' style='border:0;padding:0'>{ui.icon('gavel')}<span>This starts a <b>legal step</b> against "
                            f"<b>{html.escape(b['name'])}</b> ({'it goes to your advocate first' if step == 4 else 'the ODR filing pack is prepared'}). "
                            f"Continue?</span></div>", unsafe_allow_html=True)
                y1, y2, _ = st.columns([1.2, 1, 3])
                if y1.button("Yes, approve", type="primary", key=f"ap-{cid}", width="stretch"):
                    st.session_state.pop(f"confirm-{cid}", None)
                    act({"action": "approve"}, f"Approved: {b['name']}")
                if y2.button("Cancel", key=f"cn-{cid}", width="stretch"):
                    st.session_state.pop(f"confirm-{cid}", None)
                    st.rerun()
        st.markdown(ui.letter(prof, b["contact_name"], b["name"], dr.get("subject", ""), dr.get("body", ""), f.get("as_of"),
                              footer=f"To {html.escape(to)} · Prepared with DuesPilot"), unsafe_allow_html=True)

    st.write("")
    t1, t2, t3, t4 = st.tabs(["Amounts & calculation", "Law cited", "Buyer history", "AI reasoning steps"])
    with t1:
        rows = [{"Invoice": i["invoice_no"], "Status": ui.STATUS_STYLE.get(i["status"], (i["status"],))[0], "Accepted": ui.d(i["acceptance_date"]),
                 "Due": ui.d(i["due_date"]), "Days late": i["days_overdue"], "Outstanding": inr(i["outstanding"]),
                 "Interest": inr(i["interest"], paise=True)} for i in f["chase"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Interest: MSMED Act s.16, compound with monthly rests at 3× the RBI Bank Rate, calculated by code (never by the AI).")
        for i in f["chase"]:
            if i["interest_periods"]:
                with st.expander(f"Month-by-month calculation · {i['invoice_no']}"):
                    st.caption(f"{i['acceptance_basis']} {i['interest_note']}")
                    st.dataframe(pd.DataFrame([{"From": q["from"], "To (excl.)": q["to"], "Days": q["days"], "Base": inr(q["base"], paise=True),
                                                "Rate p.a.": f"{q['rate_pct']}%", "Interest": inr(q["interest"], paise=True)}
                                               for q in i["interest_periods"]]), hide_index=True, width="stretch")
        for i in f["disputed"]:
            st.warning(f"Not chased (disputed): {i['invoice_no']}: {i['objection_note']}", icon=":material/gavel:")
    with t2:
        law = p.get("law") or []
        if not law:
            st.caption("No law cited: a friendly reminder doesn't quote sections.")
        for x in law:
            with st.expander(f"{x['cite']} · {x.get('how', '')}"):
                st.write(x["text"])
                st.caption(f"Source: {x['url']}")
    with t3:
        ev = [(m["sent_on"], f"Sent: {ui.STEP_META[m['step']][0]} · {ui.QUEUE_META.get(m['status'], (m['status'].replace('_', ' '),))[0]}") for m in store.messages(b["buyer_id"])]
        ev += [(r["on_date"], f"Buyer {r['kind'].replace('_', ' ')}: {r['text']}") for r in store.replies(b["buyer_id"])]
        for when, text in sorted(ev, reverse=True)[:12]:
            st.markdown(f"<div class='dp-feed'><span class='w'>{ui.d(when)}</span> · {html.escape(text)}</div>", unsafe_allow_html=True)
        if not ev:
            st.caption("No earlier follow-ups.")
    with t4:
        emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
        st.markdown("<div class='dp-trace'>" + "<br>".join(html.escape(emoji.sub("", t).strip()) for t in (p.get("trace") or [])) + "</div>",
                    unsafe_allow_html=True)
