"""Reusable product pieces: the AI preparation run, the upload dialog, the case dialog used on Follow-ups, downloads."""
from __future__ import annotations

import html
import re
from datetime import date, timedelta

import streamlit as st
import ui

from duespilot import config as C
from duespilot import store, workflow
from duespilot.delivery import resolve
from duespilot.ladder import STEP_LABEL, Step
from duespilot.ledger import load_excel
from duespilot.money import inr

SAMPLE = C.SYNTHETIC_DIR / "sri_lakshmi_ledger_dec2026.xlsx"


# ---------- where an approved letter goes ----------
def route_text(step: int, buyer: dict) -> str:
    if step == 4:
        return f"{ui.icon('gavel')}<span>On approval this goes to your <b>advocate's queue</b> first. Once they approve it, it is delivered as an email with the PDF notice.</span>"
    if step == 5:
        return f"{ui.icon('folder')}<span>On approval DuesPilot builds the <b>ODR filing pack</b> (claim, invoices, interest, timeline) and moves it to <b>ODR · to file</b>.</span>"
    to = (buyer.get("finance_email") or buyer["email"]) if step == 3 else buyer["email"]
    return f"{ui.icon('send')}<span>On approval this is <b>emailed to {html.escape(to)}</b> with the letter attached as a PDF, then tracked under <b>Awaiting reply</b>.</span>"


ROUTED_TOAST = {"sent": "Emailed to the buyer → Follow-ups · Awaiting reply", "with_advocate": "Sent to your advocate → Follow-ups · With advocate",
                "ready_to_file": "ODR pack built → Follow-ups · ODR to file"}


def pending_cases() -> list[dict]:
    cyc = store.latest_cycle()
    if not cyc:
        return []
    rows = store.cases(cyc["cycle_id"], "pending_approval")
    return sorted(rows, key=lambda c: (-int(c["step"] or 0), -float(c["payload"]["facts"]["total_claim"])))


# ---------- the AI run ----------
def run_prepare(today: date | None = None) -> int:
    """Plan this week's cycle and let the agent draft every actionable buyer, showing progress live."""
    from duespilot.agent.graph import prepare_cases
    from duespilot.agent.planner import plan_cycle

    today = today or C.today()
    _, cases = plan_cycle(today)
    todo = [c for c in cases if not c["decision"]["is_hold"]]
    with st.status(f"DuesPilot AI is preparing {len(todo)} follow-ups ({len(cases) - len(todo)} buyers on hold)…", expanded=True) as box:
        bar = st.progress(0.0, text="Checking invoices against the law, calculating interest, drafting letters…")
        for k, (c, v, err) in enumerate(prepare_cases(todo), 1):
            name = c["facts"]["buyer"]["name"]
            if err is None:
                step = int((v.get("strategy") or {}).get("step") or 0)
                st.markdown(f"✓ **{html.escape(name)}**: {STEP_LABEL[Step(step)] if step else 'no action'} drafted and checked")
            else:
                st.markdown(f"**{html.escape(name)}**: could not be drafted ({html.escape(str(err)[:90])}). You can retry it from Approvals.")
            bar.progress(k / max(len(todo), 1), text=f"{k} of {len(todo)} done")
        box.update(label=f"Done: {len(todo)} letters drafted and checked, ready for your approval", state="complete", expanded=False)
    return len(todo)


# ---------- upload ----------
@st.dialog("Upload this week's ledger", width="large")
def upload_dialog() -> None:
    st.markdown("Export **Bills receivable**, **Receipts** and **Parties** from Tally as one Excel file. "
                "DuesPilot checks every row, loads the good ones, then drafts this week's follow-ups.")
    up = st.file_uploader("Tally export (.xlsx)", type=["xlsx"], label_visibility="collapsed")
    c1, c2 = st.columns(2)
    use_sample = c1.toggle("Use the sample ledger instead", value=up is None, disabled=up is not None)
    c2.download_button("Download sample (format reference)", SAMPLE.read_bytes(), icon=":material/download:", file_name=SAMPLE.name, width="stretch")
    src = up or (SAMPLE if use_sample else None)
    if src is None:
        return
    ld = load_excel(src)
    if not ld.ok:
        st.error(ld.fatal)
        return
    k1, k2, k3 = st.columns(3)
    ui.kpi(k1, "Invoices", str(len(ld.invoices)), up.name if up else SAMPLE.name, icon="receipt_long")
    ui.kpi(k2, "Buyers", str(len(ld.buyers)), "from the Parties sheet", icon="apartment")
    ui.kpi(k3, "Rows to fix", str(len(ld.issues)), "skipped until fixed" if ld.issues else "all rows valid", icon="verified_user")
    if ld.issues:
        with st.expander(f"{len(ld.issues)} rows have problems and will be skipped", expanded=True):
            st.dataframe([{"Sheet": i.sheet, "Row": i.row, "Invoice": i.ref, "Problem": i.problem} for i in ld.issues],
                         hide_index=True, width="stretch")
    st.caption("Your history, buyer replies and promises are kept. Only invoices and receipts are refreshed.")
    if st.button("Load and draft this week's follow-ups", icon=":material/auto_awesome:", type="primary", width="stretch"):
        store.replace_ledger(ld.buyers, ld.invoices)
        store.audit("owner", "upload_ledger", detail=f"{len(ld.invoices)} invoices, {len(ld.issues)} issues")
        n = run_prepare()
        st.session_state["flash"] = f"Ledger loaded and {n} letters drafted. Review them below."
        st.session_state.pop("sel", None)
        ui.go("views/approvals.py")


# ---------- downloads ----------
def downloads(m: dict, key: str) -> None:
    d = m["meta"].get("delivered") or {}
    pdf, eml = resolve(d.get("pdf")), resolve(d.get("eml"))
    cols = st.columns(2)
    if pdf and pdf.exists():
        cols[0].download_button("Letter (PDF)", pdf.read_bytes(), icon=":material/download:", file_name=pdf.name, key=f"pdf-{key}", width="stretch")
    if eml and eml.exists():
        cols[1].download_button("Email (.eml)", eml.read_bytes(), icon=":material/download:", file_name=eml.name, key=f"eml-{key}", width="stretch")


def due_now(buyer_id: str) -> float:
    return float(sum(a.outstanding for _, a in workflow.overdue_invoices(buyer_id, C.today())))


# ---------- the advocate's desk ----------
ADVOCATE = {"name": "Adv. R. Srinivasan", "firm": "Srinivasan & Associates, Advocates", "enrol": "Enrolment No. MS/1124/2008",
            "city": "High Court Road, Chennai 600104"}  # fictional counsel for the demo business


def _checks(body: str, prof: dict) -> list[tuple[str, bool]]:
    low = body.lower()
    return [("Supplier's Udyam registration quoted", prof.get("udyam_number", "~").lower() in low),
            ("Every invoice listed with its due date (s.15)", "due" in low and "invoice" in low),
            ("Interest claimed as per s.16 (amounts verified by calculator)", "s.16" in low or "section 16" in low),
            ("Clear demand with a 15-day period to pay", "15 days" in low or "fifteen days" in low),
            ("Next step stated: reference to the Facilitation Council (s.18)", "s.18" in low or "section 18" in low),
            ("Issued without prejudice to other rights", "without prejudice" in low)]


def advocate_desk(m: dict, b, prof: dict) -> None:
    """A legal notice waiting for counsel: review checklist, edit, sign and issue (email + registered post), or send back."""
    mid = m["id"]
    issued = [x for x in store.workflow_messages() if x["meta"].get("notice_ref")]
    ref = f"LN/{C.today():%Y}/{len(issued) + 1:04d}"  # sequential, so two notices never share a number
    received = date.fromisoformat(m["sent_on"])
    st.markdown(f"""<div class="dp-adv">{ui.avatar(ADVOCATE['name'], 46)}<div style="flex:1"><div class="nm">{ADVOCATE['name']}</div>
        <div class="meta">{ADVOCATE['firm']} · {ADVOCATE['enrol']} · counsel for {html.escape(prof['name'])}</div></div>
        <span class="dp-sla">Received {received:%d %b} · review due {received + timedelta(days=3):%d %b}</span></div>""", unsafe_allow_html=True)
    st.write("")
    left, right = st.columns([1.55, 1], gap="large")
    with right:
        st.markdown("**Review checklist**")
        st.caption("Auto-checked against the draft. Counsel confirms before signing.")
        body_now = st.session_state.get(f"ab-{mid}", m["body"])
        for label, ok in _checks(body_now, prof):
            st.markdown(f"<div class='dp-feed' style='border:0;padding:4px 0'><span class='msi' style='color:{'#12B76A' if ok else '#F79009'}'>{'check_circle' if ok else 'error'}</span>{label}</div>", unsafe_allow_html=True)
        st.divider()
        modes = st.multiselect("Dispatch by", ["Email", "Registered Post A/D", "Speed Post"], default=["Email", "Registered Post A/D"], key=f"dm-{mid}")
        sure = st.checkbox("I have reviewed this notice and authorise its issue on the client's behalf", key=f"ok-{mid}")
        if st.button("Sign & issue notice", icon=":material/draw:", type="primary", width="stretch", disabled=not (sure and modes), key=f"aa-{mid}"):
            subj = st.session_state.get(f"as-{mid}", m["subject"].replace("DRAFT - ", ""))
            body = st.session_state.get(f"ab-{mid}", m["body"])
            # the claim must survive the advocate's edits: same total and the same invoice numbers as the approved draft
            must = re.findall(r"[A-Z]{2,}/\d{2}-\d{2}/\d{3,}", m["body"]) + [inr(m["meta"].get("total_claim", 0))]
            missing = [x for x in must if x not in body]
            if missing:
                st.error("The edited notice no longer matches the approved claim (missing: " + ", ".join(missing[:4]) + "). "
                         "Restore these before signing.", icon=":material/error:")
                return
            rpad = f"RL{abs(hash(ref)) % 10**9:09d}IN" if any("Post" in x for x in modes) else ""
            signed = (f"Ref. No.: {ref}\n\n{body.strip()}\n\nIssued through counsel:\n{ADVOCATE['name']}\n{ADVOCATE['firm']} · {ADVOCATE['enrol']}\n"
                      f"{ADVOCATE['city']}\nCounsel for {prof['name']}\n\nSent by: {' and '.join(modes)}" + (f" ({rpad})" if rpad else ""))
            workflow.advocate_approve(mid, ADVOCATE["name"], subj, signed)
            store.update_message(mid, None, notice_ref=ref, rpad=rpad, dispatch=modes, signed_on=C.today().isoformat())
            st.session_state["flash"] = (f"Notice {ref} to {b.name} signed by {ADVOCATE['name']} and issued by {' + '.join(modes)}"
                                         f"{' · tracking ' + rpad if rpad else ''} → Awaiting reply.")
            st.rerun()
        with st.popover("↩️ Request changes", width="stretch"):
            note = st.text_area("What should change?", placeholder="e.g. attach the purchase orders and the delivery challans", key=f"an-{mid}")
            if st.button("Send back to client", key=f"rt-{mid}", type="primary"):
                workflow.advocate_return(mid, ADVOCATE["name"], note or "Changes requested")
                st.session_state["flash"] = f"{ADVOCATE['name']} sent the notice for {b.name} back with comments. It will be redrafted next week."
                st.rerun()
    with left:
        tp, te = st.tabs(["Notice as it will be issued", "Edit"])
        with te:
            st.text_input("Subject", m["subject"].replace("DRAFT - ", ""), key=f"as-{mid}")
            st.text_area("Notice", m["body"], height=460, key=f"ab-{mid}")
            st.caption("Edits show in the preview tab. The DRAFT line is removed and the counsel block added on signing.")
        with tp:
            preview = (f"Ref. No.: {ref}\n\n" + st.session_state.get(f"ab-{mid}", m["body"]).replace("DRAFT - review with your advocate or CA before sending.", "").strip()
                       + f"\n\nIssued through counsel:\n{ADVOCATE['name']}\n{ADVOCATE['firm']}")
            st.markdown("<div style='text-align:right;margin-bottom:-4px'><span class='dp-stamp'>PENDING COUNSEL SIGNATURE</span></div>"
                        + ui.letter(prof, b.contact_name, b.name, st.session_state.get(f"as-{mid}", m["subject"].replace("DRAFT - ", "")), preview,
                                    m["sent_on"], legal=True, footer=f"Legal notice · {ref} · prepared with DuesPilot"), unsafe_allow_html=True)


# ---------- one item on the follow-ups board ----------
@st.dialog("Follow-up", width="large")
def case_dialog(mid: str) -> None:
    m = store.message(mid)
    b = store.buyer(m["buyer_id"])
    prof = store.get_profile().model_dump(mode="json")
    st.markdown(f"### {html.escape(b.name)}")
    st.markdown(ui.queue_pill(m["status"]) + ui.step_pill(m["step"]) + ui.pill(f"Claim {inr(m['meta'].get('total_claim', 0))}") +
                ui.pill(f"{'Approved' if m['status'] == 'with_advocate' else 'Sent'} {ui.d(m['sent_on'])}"), unsafe_allow_html=True)
    st.caption(f"{b.contact_name} · {b.contact_role} · {m['to_addr']}")
    s = m["status"]

    if s == "with_advocate":
        advocate_desk(m, b, prof)
        return
    if m["meta"].get("notice_ref"):
        st.markdown(ui.pill(f"{ui.icon('gavel', 14)} Notice {m['meta']['notice_ref']}") +
                    ui.pill(f"Signed by {m['meta'].get('advocate', '')}") +
                    (ui.pill(f"{ui.icon('local_post_office', 14)} RPAD {m['meta']['rpad']}") if m["meta"].get("rpad") else ""), unsafe_allow_html=True)

    st.markdown(ui.letter(prof, b.contact_name, b.name, m["subject"], m["body"], m["sent_on"]), unsafe_allow_html=True)
    if m["meta"].get("delivered"):
        downloads(m, f"dlg-{mid}")

    if s == "sent":
        st.markdown("#### What did the buyer do?")
        due = due_now(m["buyer_id"])
        c1, c2, c3, c4 = st.columns(4)
        if c1.button(f"Paid {inr(due)}" if due else "Interest paid", icon=":material/payments:", type="primary", width="stretch", key=f"pf-{mid}"):
            r = workflow.log_outcome(mid, "paid", amount=due)
            st.toast("Payment recorded", icon=":material/payments:")
            st.session_state["flash"] = f"{b.name}: payment recorded on {len(r.get('applied', []))} invoice(s) → Paid. Dashboard updated."
            st.rerun()
        with c2.popover("Promised", icon=":material/event:", width="stretch"):
            pdate = st.date_input("Promised date", C.today() + timedelta(days=7), min_value=C.today(), format="DD/MM/YYYY", key=f"pd-{mid}")
            note = st.text_input("Note", placeholder="e.g. RTGS after the board meeting", key=f"pn-{mid}")
            if st.button("Save promise", type="primary", key=f"ps-{mid}"):
                workflow.log_outcome(mid, "promised", promise_date=pdate, note=note)
                st.session_state["flash"] = f"{b.name} promised {pdate:%d %b}. DuesPilot holds follow-ups until then → Promised."
                st.rerun()
        with c3.popover("Part paid", icon=":material/receipt_long:", width="stretch"):
            amt = st.number_input("Amount received (₹)", min_value=1.0, value=max(1.0, round(due / 2, -3)), step=1000.0, key=f"pa-{mid}")
            if st.button("Record payment", type="primary", key=f"pr-{mid}"):
                workflow.log_outcome(mid, "paid", amount=amt)
                st.session_state["flash"] = f"{b.name}: {inr(amt)} recorded against the oldest invoices. The rest stays in follow-up."
                st.rerun()
        with c4.popover("Disputes", icon=":material/report:", width="stretch"):
            note = st.text_area("What is the dispute?", placeholder="e.g. 200 cartons damaged; wants a credit note", key=f"dn-{mid}")
            if st.button("Mark disputed", type="primary", key=f"ds-{mid}"):
                workflow.log_outcome(mid, "disputed", note=note)
                st.session_state["flash"] = f"{b.name} marked disputed → DuesPilot will not chase until it is resolved."
                st.rerun()
    elif s == "promised":
        st.info(f"Promised to pay by **{ui.d(m['meta'].get('promise_date'))}**. DuesPilot holds follow-ups until then; "
                f"if unpaid after that date, the next weekly run escalates one step.", icon=":material/event:")
        due = due_now(m["buyer_id"])
        if st.button(f"They paid {inr(due)}", icon=":material/payments:", type="primary", key=f"pp-{mid}"):
            workflow.log_outcome(mid, "paid", amount=due)
            st.session_state["flash"] = f"{b.name} paid → Paid. Dashboard updated."
            st.rerun()
    elif s == "disputed":
        last = next((r for r in store.replies(m["buyer_id"]) if r["kind"] == "dispute"), None)
        st.warning(f"**Dispute:** {last['text'] if last else 'not recorded'}", icon=":material/report:")
        if st.button("Dispute resolved: resume follow-ups", icon=":material/check_circle:", key=f"dr-{mid}"):
            store.add_reply(m["buyer_id"], C.today(), "note", "Dispute resolved", None)
            store.update_message(mid, "sent", last_note="Dispute resolved")
            st.session_state["flash"] = f"{b.name}: dispute resolved → back to Awaiting reply."
            st.rerun()
    elif s == "ready_to_file":
        pack = resolve(m["meta"].get("odr_pack"))
        c1, c2 = st.columns(2)
        if pack and pack.exists():
            c1.download_button("ODR filing pack (PDF)", pack.read_bytes(), icon=":material/download:", file_name=pack.name, width="stretch", key=f"op-{mid}")
        c2.link_button("Open the MSME ODR portal", "https://odr.msme.gov.in", icon=":material/open_in_new:", width="stretch")
        ref = st.text_input("ODR reference number (after you file)", placeholder="e.g. ODR/TN/2026/012345", key=f"or-{mid}")
        if st.button("Mark as filed", icon=":material/account_balance:", type="primary", disabled=not ref, key=f"of-{mid}"):
            workflow.mark_filed(mid, ref)
            st.session_state["flash"] = f"{b.name}: ODR case filed ({ref}) → ODR · filed."
            st.rerun()
    elif s == "filed":
        st.success(f"Filed with the Facilitation Council · reference **{m['meta'].get('odr_reference', '-')}** · {ui.d(m['meta'].get('filed_on'))}",
                   icon=":material/account_balance:")
        due = due_now(m["buyer_id"])
        if due and st.button(f"Settled: buyer paid {inr(due)}", icon=":material/payments:", key=f"fs-{mid}"):
            workflow.log_outcome(mid, "paid", amount=due)
            st.session_state["flash"] = f"{b.name} settled → Paid."
            st.rerun()
    elif s == "closed":
        st.success(f"Received **{inr(m['meta'].get('paid_amount', 0))}** on {ui.d(m['meta'].get('outcome_on'))}.", icon=":material/check_circle:")


# ---------- source-of-truth drawer (slides in from the right) ----------
def _pdf_viewer_html(url: str, cited_page: int | None, passage: str | None, cite: str) -> str:
    import base64

    from duespilot.law import sources as S

    n = S.page_count(url)
    frac = S.highlight_position(url, cited_page, passage, scale=1.4) if (cited_page and passage) else 0.0
    pages, nav = [], []
    for p in range(1, n + 1):
        img = base64.b64encode(S.render_page(url, p, passage if p == cited_page else None, scale=1.4)).decode()
        tag = f'<div class="tag">Cited here · {html.escape(cite)}</div>' if p == cited_page else ""
        pages.append(f'<div class="pg{" cited" if p == cited_page else ""}" id="p{p}">{tag}<img src="data:image/jpeg;base64,{img}">'
                     f'<div class="no">Page {p} of {n}</div></div>')
        nav.append(f'<a href="#" onclick="go({p});return false" class="{"on" if p == cited_page else ""}">{p}</a>')
    return f"""<html><head><style>
body{{margin:0;background:#E9ECF2;font-family:Inter,-apple-system,Segoe UI,sans-serif}}
.bar{{position:sticky;top:0;z-index:2;background:rgba(255,255,255,.92);backdrop-filter:blur(6px);border-bottom:1px solid #E4E7EC;
 padding:8px 14px;display:flex;gap:6px;align-items:center;font-size:12px;color:#475467}}
.bar a{{display:inline-block;min-width:22px;text-align:center;padding:3px 6px;border-radius:7px;color:#344054;text-decoration:none;font-weight:600}}
.bar a:hover{{background:#F2F4F7}} .bar a.on{{background:#0F766E;color:#fff}}
.wrap{{padding:18px 22px 40px}} .pg{{position:relative;background:#fff;margin:0 auto 18px;max-width:900px;box-shadow:0 8px 24px rgba(16,24,40,.12);border-radius:4px}}
.pg img{{width:100%;display:block;border-radius:4px}} .pg.cited{{outline:2px solid #0F766E;outline-offset:3px}}
.no{{position:absolute;right:10px;bottom:8px;font-size:11px;color:#667085;background:rgba(255,255,255,.9);padding:2px 8px;border-radius:99px}}
.tag{{position:absolute;left:12px;top:-14px;background:#0F766E;color:#fff;font-size:12px;font-weight:700;
 padding:5px 12px;border-radius:99px;box-shadow:none}}
</style></head><body><div class="bar"><b style="margin-right:6px">Pages</b>{''.join(nav)}</div><div class="wrap">{''.join(pages)}</div>
<script>
// scroll only this viewer (never the page behind it)
function go(p){{var e=document.getElementById('p'+p); window.scrollTo({{top:e.offsetTop-54, behavior:'smooth'}});}}
function land(){{var c=document.getElementById('p{cited_page or 1}'); if(!c) return; var img=c.querySelector('img');
  var y=c.offsetTop + (img ? img.offsetHeight*{frac:.4f} : 0) - 140; window.scrollTo({{top:Math.max(0,y)}});}}
window.addEventListener('load', function(){{setTimeout(land, 60);}});</script>
</body></html>"""


def _web_viewer_html(url: str, passage: str, doc: dict, label: str = "Cited passage") -> str:
    from duespilot.law import sources as S

    before, cited, after = S.html_excerpt(url, passage) if passage else ("", "", S.html_text(url)[:6000])
    before = before[-420:]
    before = before[before.find(". ") + 2:] if ". " in before else before  # start at a sentence, not mid-menu
    return f"""<html><head><style>
body{{margin:0;background:#E9ECF2;font-family:Georgia,'Times New Roman',serif}}
.chrome{{position:sticky;top:0;background:#F9FAFB;border-bottom:1px solid #E4E7EC;padding:8px 14px;font:12px Inter,-apple-system,sans-serif;color:#475467;display:flex;gap:8px;align-items:center}}
.url{{flex:1;background:#fff;border:1px solid #E4E7EC;border-radius:99px;padding:4px 12px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}}
.paper{{background:#fff;max-width:820px;margin:20px auto 40px;padding:34px 42px;box-shadow:0 8px 24px rgba(16,24,40,.12);border-radius:6px;
 font-size:15px;line-height:1.75;color:#1D2939}}
h2{{font-family:Inter,-apple-system,sans-serif;font-size:18px;margin:0 0 4px;color:#101828}} .iss{{font:12px Inter,sans-serif;color:#667085;margin-bottom:18px}}
.dim{{color:#667085}} mark{{background:linear-gradient(180deg,rgba(253,224,71,.25),rgba(253,224,71,.65));padding:2px 0;border-left:3px solid #0F766E;
 padding-left:6px;color:#101828}}
.tag{{display:inline-block;font:700 11px Inter,sans-serif;color:#fff;background:#0F766E;padding:3px 10px;border-radius:99px;margin:6px 0}}
</style></head><body><div class="chrome"><span class="url">{html.escape(url)}</span> saved official copy</div>
<div class="paper"><h2>{html.escape(doc['title'])}</h2><div class="iss">{html.escape(doc['issuer'])}</div>
<span class="dim">{"…" + html.escape(before) if before else ""}</span><br><span class="tag" id="cited">{html.escape(label)}</span><br><mark>{html.escape(cited)}</mark>
<span class="dim">{html.escape(after[:1400])}…</span></div>
<script>window.addEventListener('load',function(){{var c=document.getElementById('cited'); if(c) window.scrollTo({{top:Math.max(0,c.offsetTop-120)}});}});</script></body></html>"""


@st.dialog("Source document", width="large")
def source_drawer(src: dict) -> None:
    """The exact official document behind a citation, opened at the cited page with the passage highlighted."""
    from duespilot.law import sources as S

    d = S.doc_for(src["url"])
    st.markdown('<div class="dp-drawer-mark"></div>', unsafe_allow_html=True)
    if not d or not d["exists"]:
        st.warning("The saved copy of this document is missing. Open the official page instead.")
        st.link_button("Open the official source", src["url"], icon=":material/open_in_new:")
        return
    passage = src.get("text")
    page = S.locate(src["url"], passage) if (passage and d["kind"] == "pdf") else None
    where = f"Page {page} of {S.page_count(src['url'])}" if page else ("Official web page" if d["kind"] == "html" else "")
    st.markdown(f"""<div class="dp-src-head"><div class="ic">{ui.icon('picture_as_pdf' if d['kind'] == 'pdf' else 'language', 24)}</div><div>
        <div class="t">{html.escape(d['title'])}</div><div class="s">{html.escape(d['issuer'])}</div>
        <div style="margin-top:8px">{ui.pill(ui.icon('verified', 14) + ' Official source', *ui.GREEN[:2])}{ui.pill(html.escape(src.get('cite', d['short'])), '#344054', '#F2F4F7') if src.get('cite') else ''}
        {ui.pill(where) if where else ''}</div></div></div>""", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    c1.download_button("Download the original file", d["path"].read_bytes(), icon=":material/download:", file_name=d["path"].name, width="stretch", key=f"dl-{d['file']}-{page}")
    c2.link_button("Open on the official website", src["url"], icon=":material/open_in_new:", width="stretch")
    if d["kind"] == "pdf":
        st.iframe(_pdf_viewer_html(src["url"], page, passage, src.get("cite", "")), height=760)
    else:
        st.iframe(_web_viewer_html(src["url"], passage or "", d, src.get("label", "Cited passage")), height=760)


# ---------- notifications (the bell in the top bar) ----------
def notifications() -> list[dict]:
    """What needs the owner now, newest-first, each with a link to the page where it is handled."""
    pend = pending_cases()
    wf = store.workflow_messages()
    names = {b.buyer_id: b.name for b in store.buyers()}
    out = []
    if pend:
        out.append({"icon": "auto_awesome", "tone": "#0F766E", "urgent": True, "count": len(pend), "page": "views/approvals.py", "cta": "Review letters",
                    "title": f"{len(pend)} AI-drafted letters waiting for your approval",
                    "sub": f"{ui.lakh(sum(float(c['payload']['facts']['total_claim']) for c in pend))} to recover this week"})
    for m in wf:
        nm = names.get(m["buyer_id"], m["buyer_id"])
        if m["status"] == "with_advocate":
            out.append({"icon": "gavel", "tone": "#B54708", "urgent": True, "page": "views/followups.py", "cta": "Review notice",
                        "title": f"Legal notice for {nm} awaits counsel's signature", "sub": f"Approved {ui.d(m['sent_on'])} · {ui.lakh(m['meta'].get('total_claim', 0))}"})
        elif m["status"] == "ready_to_file":
            out.append({"icon": "account_balance", "tone": "#B54708", "urgent": True, "page": "views/followups.py", "cta": "File ODR case",
                        "title": f"ODR case for {nm} is ready to file", "sub": f"Filing pack prepared {ui.d(m['sent_on'])} · {ui.lakh(m['meta'].get('total_claim', 0))}"})
    soon = (C.today() + timedelta(days=10)).isoformat()
    for m in wf:
        nm = names.get(m["buyer_id"], m["buyer_id"])
        if m["status"] == "promised" and (m["meta"].get("promise_date") or "9999") <= soon:
            out.append({"icon": "event", "tone": "#344054", "page": "views/followups.py", "cta": "See promise",
                        "title": f"{nm} promised to pay on {ui.d(m['meta']['promise_date'])}", "sub": "DuesPilot holds follow-ups until then"})
        elif m["status"] == "disputed":
            out.append({"icon": "report", "tone": "#B42318", "page": "views/followups.py", "cta": "View dispute",
                        "title": f"{nm} has disputed the dues", "sub": "Not chased until it is resolved"})
    return out
