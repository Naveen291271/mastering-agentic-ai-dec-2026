"""Agent tests run OFFLINE (safe templates), so they are free and deterministic."""
from duespilot.agent import graph as G
from duespilot.agent.critic import check
from duespilot.agent.planner import plan_cycle
from duespilot.agent.templates import render
from duespilot.ladder import Step


def test_cycle_matches_designed_scenarios(demo):
    _, cases = plan_cycle()
    rec = {c["facts"]["buyer"]["buyer_id"]: c["decision"]["recommended"] for c in cases}
    assert rec["B01"] == 4 and rec["B02"] == 2 and rec["B03"] == 3 and rec["B07"] == 2 and rec["B11"] == 5
    assert rec["B08"] == "hold_recent_contact" and rec["B10"] == "hold_notice_period"
    assert "B05" not in rec and "B12" not in rec  # nothing due


def test_every_template_passes_the_critic(demo):
    _, cases = plan_cycle()
    for c in cases:
        if c["decision"]["is_hold"]:
            continue
        for st in c["decision"]["allowed"]:
            for waiver in (True, False):
                s, b = render(Step(st), c["facts"], c["profile"], offer_waiver=waiver)
                assert check(Step(st), s, b, c["facts"], offer_waiver=waiver).passed


def test_critic_catches_invented_numbers_law_and_threats(demo):
    _, cases = plan_cycle()
    c = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B02")
    s, b = render(Step.FIRM, c["facts"], c["profile"])
    assert not check(Step.FIRM, s, b.replace("₹58,189", "₹60,000"), c["facts"]).passed
    assert not check(Step.FIRM, s, b + "\nSee also section 43 of the Companies Act.", c["facts"]).passed
    assert not check(Step.FIRM, s, b + "\nWe will file a police complaint.", c["facts"]).passed
    assert not check(Step.FIRM, s, b + "\nOur lawyer will take legal action.", c["facts"]).passed


def test_hitl_nothing_sent_until_approved_and_resume_after_restart(demo):
    _, cases = plan_cycle()
    c = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B02")
    v = G.start_case(c)
    assert G.is_paused(c["case_id"])
    assert not [m for m in demo.messages("B02") if m["case_id"]]  # nothing recorded while paused
    assert v["draft"]["by"] == "safe template"  # offline mode
    G.graph.cache_clear()  # simulate an app restart: a fresh graph object reading the same checkpoint DB
    out = G.resume_case(c["case_id"], {"action": "approve"})
    assert out["result"]["status"] == "approved"
    sent = [m for m in demo.messages("B02") if m["status"] == "sent" and m["case_id"]]
    assert len(sent) == 1 and sent[0]["to_addr"] == c["facts"]["buyer"]["email"]


def test_skip_and_edit_paths(demo):
    _, cases = plan_cycle()
    c3 = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B03")
    G.start_case(c3)
    out = G.resume_case(c3["case_id"], {"action": "skip"})
    assert out["result"]["status"] == "skipped" and not [m for m in demo.messages("B03") if m["case_id"]]
    c6 = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B06")
    v = G.start_case(c6)
    body = v["draft"]["body"] + "\nPS: I will call you on Monday."
    out = G.resume_case(c6["case_id"], {"action": "edit", "subject": v["draft"]["subject"], "body": body})
    msg = [m for m in demo.messages("B06") if m["status"] == "sent" and m["case_id"]][0]
    assert "call you on Monday" in msg["body"] and msg["to_addr"].startswith("finance@")  # tax note goes to finance


def test_odr_pack_generated(demo):
    _, cases = plan_cycle()
    c = next(x for x in cases if x["facts"]["buyer"]["buyer_id"] == "B11")
    G.start_case(c)
    out = G.resume_case(c["case_id"], {"action": "approve"})
    assert out["result"]["odr_pack"].endswith(".pdf")
