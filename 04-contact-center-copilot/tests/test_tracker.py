from copilot.tracker import (
    TrackState,
    escalation_needed,
    is_substantive,
    sentiment_score,
    track,
)


def run(lines):
    st = TrackState()
    for i, (sp, text) in enumerate(lines):
        track(st, sp, text, i)
    return st


def test_reason_entities_and_context():
    st = run(
        [
            ("customer", "My internet is down and the NW500 light is red"),
            ("customer", "I'm on Fiber 1 Gig, the 488 not acceptable error shows, I paid $45"),
        ]
    )
    assert st.reason == "connectivity"
    assert "equipment" in st.secondary
    assert st.equipment == ["NW-500"] and st.plans == ["Fiber 1 Gig"]
    assert st.sip_codes == ["488"] and st.amounts == ["$45"]
    assert st.context_terms() == ["NW-500", "Fiber 1 Gig", "488"]


def test_opening_statement_counts_double_and_ties_prefer_cancellation():
    st = run([("customer", "I want to cancel, the price is too high")])
    assert st.reason == "cancellation"
    st = run([("customer", "my bill is wrong"), ("customer", "I upgraded my plan")])
    assert st.reason == "billing"


def test_other_when_nothing_matches():
    assert TrackState().reason == "other"
    assert run([("customer", "hello there")]).reason == "other"


def test_sentiment_and_escalation():
    assert sentiment_score("thanks, that's great") > 0
    assert sentiment_score("this is ridiculous and unacceptable!") < 0
    assert sentiment_score("my router") == 0
    st = run([("customer", "this is ridiculous"), ("customer", "I'm so frustrated, awful")])
    assert escalation_needed(st)
    assert escalation_needed(run([("customer", "get me a supervisor")]))
    assert not escalation_needed(run([("customer", "my router is slow")]))


def test_cues_and_commitments():
    st = run(
        [
            ("customer", "card [CARD]"),
            ("agent", "I'll send a technician tomorrow."),
            ("customer", "it's working now, thanks"),
            ("customer", "ZIP 73301"),
        ]
    )
    assert st.card_cue and st.resolved_cue
    assert st.commitments == ["I'll send a technician tomorrow"]
    assert st.zips == ["73301"]


def test_substantive():
    assert is_substantive("my router light is red")
    assert not is_substantive("yes okay")
    assert not is_substantive("10000002 4321")
