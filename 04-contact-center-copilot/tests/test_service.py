import time

import pytest

from copilot.actions import PolicyError
from copilot.config import Settings
from copilot.service import Conflict, Copilot, NotFound


def say(cp, s, agent, *lines):
    out = []
    for line in lines:
        speaker, text = ("agent", line[2:]) if line.startswith("a:") else ("customer", line)
        out += cp.add_segment(s.id, agent, speaker, text)
    return out


def test_cited_reply_actions_and_masked_transcript(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-10000002")
    new = say(copilot, s, a, "The LOS light on my NW-500 is red")
    reply = next(x for x in new if x.kind == "reply")
    art = copilot.index.get(reply.citations[0].article_id, a.groups)
    assert art.slug == "nw-500-status-lights"
    assert all(q in art.body for q in reply.citations[0].quotes)
    assert {x.action for x in new if x.kind == "action"} == {"schedule_technician", "create_case"}
    say(copilot, s, a, "my account is 10000002")
    assert s.segments[-1] == ("customer", "my account is [NUM ••0002]")


def test_context_carries_device_across_turns(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    say(copilot, s, a, "a:Is your router the NW-900 mesh model?")
    new = say(copilot, s, a, "yes, and the ring light turned purple")
    reply = next(x for x in new if x.kind == "reply")
    assert copilot.index.get(reply.citations[0].article_id, a.groups).slug == (
        "nw-900-status-lights"
    )


def test_each_article_suggested_once(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    first = say(copilot, s, a, "How much is the paper bill fee?")
    again = say(copilot, s, a, "How much is the paper bill fee?")
    assert any(x.kind == "reply" for x in first)
    cited_again = {c.article_id for x in again for c in x.citations}
    assert not cited_again & {c.article_id for x in first for c in x.citations if x.kind == "reply"}


def test_small_talk_gets_nothing(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    assert say(copilot, s, a, "yes okay", "hold on, my dog is barking, one second") == []


def test_card_number_alert_and_no_reply(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    new = say(copilot, s, a, "my card is 4111 1111 1111 1111 for the payment")
    assert [x.kind for x in new] == ["alert"]
    assert copilot.index.get(new[0].citations[0].article_id, a.groups).slug == "pci-card-numbers"
    assert "4111" not in s.segments[0][1]
    assert say(copilot, s, a, "card 4111 1111 1111 1111 again") == []  # alert fires once


def test_escalation_alert_offers_supervisor_once(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    new = say(copilot, s, a, "I want a supervisor right now")
    assert [x.kind for x in new] == ["alert", "action"]
    assert say(copilot, s, a, "get me your manager") == []


def test_tier1_never_offered_credit_and_cannot_approve_one(copilot, agents):
    t1, bill = agents["tier1"], agents["billing"]
    s = copilot.open(t1, "CUST-1")
    new = say(
        copilot,
        s,
        t1,
        "Can the late fee be waived?",
        "Internet was down three days, how are outage credits calculated?",
    )
    assert not any(x.action == "apply_credit" for x in new)
    with pytest.raises(PolicyError):
        copilot.act(s.id, t1, "apply_credit", 10)
    assert s.audit[-1]["decision"] == "denied"
    s2 = copilot.open(bill, "CUST-1")
    new = say(copilot, s2, bill, "When can a late fee be waived?")
    offer = next(x for x in new if x.action == "apply_credit")
    with pytest.raises(PolicyError) as e:
        copilot.decide(s2.id, bill, offer.id, approve=True, amount=75)
    assert e.value.code == "over_limit"
    done = copilot.decide(s2.id, bill, offer.id, approve=True, amount=10)
    assert done.status == "approved" and done.result["params"]["amount"] == 10
    again = copilot.decide(s2.id, bill, offer.id, approve=True, amount=10)  # retried request
    assert again.result["reference"] == done.result["reference"]
    assert len(s2.actions_taken) == 1


def test_dismiss_and_unknown_suggestion(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    new = say(copilot, s, a, "The LOS light on my NW-500 is red")
    offer = next(x for x in new if x.kind == "action")
    assert copilot.decide(s.id, a, offer.id, approve=False).status == "dismissed"
    with pytest.raises(NotFound):
        copilot.decide(s.id, a, "sg_nope", approve=True)
    reply = next(x for x in new if x.kind == "reply")
    with pytest.raises(NotFound):  # replies are not actions
        copilot.decide(s.id, a, reply.id, approve=True)


def test_sessions_belong_to_their_agent(copilot, agents):
    s = copilot.open(agents["tier1"], "CUST-1")
    with pytest.raises(NotFound):
        copilot.get(s.id, agents["billing"])
    with pytest.raises(NotFound):
        copilot.add_segment(s.id, agents["billing"], "customer", "hello there friend")


def test_summary_and_ended_session(copilot, agents):
    a = agents["tier1"]
    s = copilot.open(a, "CUST-1")
    new = say(
        copilot,
        s,
        a,
        "The LOS light on my NW-500 is red",
        "a:I'll book a technician for tomorrow.",
        "great, thank you",
    )
    offer = next(x for x in new if x.action == "schedule_technician")
    copilot.decide(s.id, a, offer.id, approve=True)
    summary = copilot.end(s.id, a)
    assert summary.disposition == "follow_up_scheduled"
    assert summary.entities.equipment == ["NW-500"]
    assert summary.actions[0].reference.startswith("WO")
    assert summary.agent_commitments == ["I'll book a technician for tomorrow"]
    assert summary.articles_used and summary.notes_source == "template"
    assert copilot.end(s.id, a) is summary
    with pytest.raises(Conflict):
        copilot.add_segment(s.id, a, "customer", "one more thing please")
    with pytest.raises(Conflict):
        copilot.decide(s.id, a, offer.id, approve=True)
    with pytest.raises(Conflict):
        copilot.act(s.id, a, "create_case")


def test_input_limits(index, embedder, agents):
    cp = Copilot(
        Settings(env="test", max_segment_chars=50, max_segments=10, max_sessions=1),
        index=index,
        embedder=embedder,
    )
    a = agents["tier1"]
    with pytest.raises(ValueError):
        cp.open(a, "not a ref")
    s = cp.open(a, None)
    with pytest.raises(Conflict):
        cp.open(a, None)
    with pytest.raises(ValueError):
        cp.add_segment(s.id, a, "robot", "hello there")
    with pytest.raises(ValueError):
        cp.add_segment(s.id, a, "customer", "x" * 51)
    with pytest.raises(ValueError):
        cp.add_segment(s.id, a, "customer", "   ")
    for _ in range(10):
        cp.add_segment(s.id, a, "agent", "ok")
    with pytest.raises(Conflict):
        cp.add_segment(s.id, a, "agent", "ok")
    with pytest.raises(PolicyError):  # no customer attached to this call
        cp.act(s.id, a, "create_case")


def test_sessions_expire(index, embedder, agents):
    cp = Copilot(Settings(env="test", session_ttl_s=60), index=index, embedder=embedder)
    s = cp.open(agents["tier1"], None)
    s.last_seen = time.time() - 61
    with pytest.raises(NotFound):
        cp.get(s.id, agents["tier1"])
