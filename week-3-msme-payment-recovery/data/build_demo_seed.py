"""Build the demo snapshot: a business that has been using DuesPilot for a while.

Uses the REAL agent pieces (law lookup, AI writer, critic, workflow routing, local delivery). Nothing is hand-written:
  1. Load the fictional ledger + imported history.
  2. Earlier actions (21-24 Dec) put 7 buyers into every pipeline queue:
       B19 firm reminder 21 Dec → paid 24 Dec            → Paid · closed
       B18 ODR pack 21 Dec → filed 23 Dec                → ODR · filed
       B15 friendly 22 Dec → buyer disputes 24 Dec       → Disputed
       B14 tax note 22 Dec → buyer promises 6 Jan        → Promised
       B13 firm reminder 23 Dec                          → Sent · awaiting reply
       B16 legal notice approved 24 Dec                  → With advocate
       B17 ODR pack approved 24 Dec                      → ODR · ready to file
  3. This week's cycle (28 Dec): the agent drafts every actionable buyer → letters waiting for approval.
  4. Save everything to data/demo_seed/ so "Reset demo" restores it instantly, with no AI calls.

Run:  uv run python -m data.build_demo_seed      (about 2 minutes, a few cents of course credit)
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from duespilot import store, workflow
from duespilot.agent import graph as G
from duespilot.agent.planner import buyer_facts, decision_dict, plan_cycle, situation
from duespilot.agent.templates import render
from duespilot.ladder import Step, decide
from duespilot.odr import build_pack


def act(bid: str, on: date, step: int) -> str:
    """Draft (AI), check, record and route one past action exactly as the live agent would."""
    prof = store.get_profile()
    b = store.buyer(bid)
    f = buyer_facts(prof, b, store.invoices(bid), on)
    state = {"case_id": f"seed-{bid}-{on:%Y%m%d}", "cycle_id": f"seed-{on:%Y%m%d}", "facts": f, "profile": prof.model_dump(mode="json"),
             "decision": decision_dict(decide(situation(f))), "trace": [],
             "strategy": {"step": step, "tone": "warm" if step == 1 else "firm" if step >= 4 else "neutral", "offer_interest_waiver": False}}
    state.update(G.law_lookup(state))
    state.update(G.writer(state))
    state.update(G.critic_node(state))
    if not state["critic"]["passed"]:
        subj, body = render(Step(step), f, state["profile"])
        state["draft"] = {"subject": subj, "body": body, "by": "safe template"}
    to = (b.finance_email or b.email) if step == 3 else b.email
    pack = None
    if step == 5:
        from duespilot.delivery import rel

        pack = rel(build_pack(state["case_id"], f, state["profile"]))
    mid = store.add_message(bid, step, on, "approved", "email", state["case_id"], to, state["draft"]["subject"], state["draft"]["body"],
                            {"law": [x["cite"] for x in state.get("law", [])], "total_claim": f["total_claim"], "by": state["draft"]["by"]})
    q = workflow.route_approved(mid, step, state["profile"], b.model_dump(mode="json"), on, odr_pack=pack)
    print(f"  {bid} step {step} on {on} -> {q} ({state['draft']['by']})")
    return mid


def main() -> None:
    print("1. base data")
    store.reset_demo(seeded=False)
    print("2. earlier actions (21-24 Dec)")
    m19 = act("B19", date(2026, 12, 21), 2)
    paid = sum((p.amount for i in store.invoices("B19") for p in i.payments), Decimal("0"))
    store.add_reply("B19", date(2026, 12, 24), "paid", f"Paid ₹{paid:,.0f} by NEFT after the reminder", None)
    store.update_message(m19, "closed", outcome="paid", paid_amount=str(paid), outcome_on="2026-12-24")
    m18 = act("B18", date(2026, 12, 21), 5)
    workflow.mark_filed(m18, "ODR/KA/2026/018742", on=date(2026, 12, 23))
    m15 = act("B15", date(2026, 12, 22), 1)
    workflow.log_outcome(m15, "disputed", on=date(2026, 12, 24),
                         note="Prakash says 400 cartons were crushed in transit and wants a credit note before paying.")
    m14 = act("B14", date(2026, 12, 22), 3)
    workflow.log_outcome(m14, "promised", on=date(2026, 12, 24), promise_date=date(2027, 1, 6),
                         note="Malathi: board approved the payment run; RTGS on 6 Jan.")
    act("B13", date(2026, 12, 23), 2)
    act("B16", date(2026, 12, 24), 4)
    act("B17", date(2026, 12, 24), 5)
    print("3. this week's cycle (28 Dec): AI drafts waiting for approval")
    _, cases = plan_cycle(date(2026, 12, 28))
    todo = [c for c in cases if not c["decision"]["is_hold"]]
    for c, v, err in G.prepare_cases(todo):
        print(f"  {c['facts']['buyer']['buyer_id']} -> {'ERROR ' + str(err)[:80] if err else v['draft']['by']}")
    print("4. saving snapshot")
    store.save_seed()
    print("done:", {k: len(store.workflow_messages(k)) for k in store.QUEUES}, "| pending:",
          len(store.cases(store.latest_cycle()["cycle_id"], "pending_approval")))


if __name__ == "__main__":
    main()
