import pytest
from pydantic import ValidationError

from piiguard.detect import Detection
from piiguard.guard import Guard, resolve
from piiguard.policy import BUILTIN, Policy

CARD = "my card is 4111 1111 1111 1111"


def test_result_never_contains_original_values():
    r = Guard().redact(CARD)
    assert r.text == "my card is [CREDIT_CARD]"
    dumped = r.model_dump_json()
    assert "4111" not in dumped and "1111 1111" not in dumped
    assert r.counts() == {"CREDIT_CARD": 1}
    assert r.entities[0].length == len("4111 1111 1111 1111")


def test_policies():
    g = Guard(policy=Policy(name="t", actions={"CREDIT_CARD": "mask_last4", "PIN": "keep"}))
    out = g.redact(CARD + " pin 4321").text
    assert out == "my card is [CREDIT_CARD ••1111] pin 4321"
    strict = Guard(policy=BUILTIN["strict"]).redact("my zip is 60614, card ending in 1111").text
    assert strict == "my zip is [ZIP], card ending in [CARD_LAST4]"
    assert Policy(name="x").action("PIN") == "redact"
    with pytest.raises(ValidationError):
        Policy(name="bad", actions={"SHOE_SIZE": "keep"})
    short = Guard(policy=Policy(name="m", actions={"PIN": "mask_last4"})).redact("pin 4321").text
    assert short == "pin [PIN]"  # too short to keep the last 4


def test_tokenize_is_stable_across_spoken_and_written_forms():
    g = Guard(policy=BUILTIN["analytics"], key=b"k1")
    a = g.redact("account 10000002").text
    b = g.redact("account one oh oh oh oh oh oh two").text
    assert a == b and a.startswith("account [ACCOUNT_NUMBER:")
    other_key = Guard(policy=BUILTIN["analytics"], key=b"k2").redact("account 10000002").text
    assert other_key != a
    assert g.redact("card 4111 1111 1111 1111").text == "card [CREDIT_CARD]"


def test_written_only_mode_misses_spoken_numbers():
    spoken = "my card is four one one one one one one one one one one one one one one one"
    assert Guard(spoken=False).redact(spoken).text == spoken
    assert Guard(spoken=False).redact(CARD).text == "my card is [CREDIT_CARD]"
    assert Guard(spoken=False).redact("dana dot w at gmail dot com").text == (
        "dana dot w at gmail dot com"
    )


def test_overlaps_resolve_to_the_specific_type():
    found = [
        Detection("NUMBER", 0, 10, 0.6, "a"),
        Detection("CREDIT_CARD", 0, 10, 0.99, "b"),
        Detection("PERSON", 12, 15, 0.7, "c"),
        Detection("EMAIL", 11, 20, 0.9, "d"),
    ]
    assert [d.type for d in resolve(found)] == ["CREDIT_CARD", "EMAIL"]


def test_empty_and_unicode_text():
    assert Guard().redact("").text == ""
    assert Guard().redact("café — 4111 1111 1111 1111 ✓").text == "café — [CREDIT_CARD] ✓"
