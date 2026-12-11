import pytest

from piiguard import detect
from piiguard.guard import Guard


def types(text):
    return [(e.type, text[e.start : e.end]) for e in Guard().redact(text).entities]


def test_validators():
    assert detect.luhn_ok("4111111111111111") and not detect.luhn_ok("4111111111111112")
    assert detect.ssn_ok("219099999")
    for bad in ("000123456", "666123456", "912345678", "123004567", "123450000", "12345"):
        assert not detect.ssn_ok(bad)
    assert detect.aba_ok("021000021") and not detect.aba_ok("021000022")
    assert not detect.aba_ok("12345")
    assert detect.nanp_ok("2025550147") and detect.nanp_ok("12025550147")
    assert not detect.nanp_ok("1025550147")
    assert detect.is_toll_free("18005550199") and not detect.is_toll_free("2025550147")


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "my card is four one one one one one one one one one one one one one one one",
            "CREDIT_CARD",
        ),
        ("card 4111 1111 1111 1112", "CREDIT_CARD"),  # misheard digit, card context
        ("my social is 219-09-9999", "US_SSN"),
        ("ssn two one nine oh nine nine nine nine nine", "US_SSN"),
        ("last four of my social 1234", "US_SSN"),
        ("call me at two oh two five five five oh one four seven", "PHONE"),
        ("my cell is 555 0147", "PHONE"),
        ("account 10000002", "ACCOUNT_NUMBER"),
        ("my pin is 4321", "PIN"),
        ("the cvv on the back of the card is 468", "CVV"),
        ("it expires 09/31", "CARD_EXPIRY"),
        ("the verification code is 551902", "OTP"),
        ("routing number 021000021", "BANK_ROUTING"),
        ("pay from my savings 123456789", "BANK_ACCOUNT"),
        ("email dana dot whitfield at gmail dot com", "EMAIL"),
        ("email dana.w@example.com", "EMAIL"),
        ("I live at 42 maple street", "ADDRESS"),
        ("born march fourteenth nineteen eighty five", "DATE_OF_BIRTH"),
        ("my dob is 03/14/1985", "DATE_OF_BIRTH"),
        ("my name is dana whitfield", "PERSON"),
        ("server at 8.8.8.8", "IP_ADDRESS"),
        ("some number 1234567", "NUMBER"),
    ],
)
def test_detects(text, expected):
    assert expected in [t for t, _ in types(text)], types(text)


@pytest.mark.parametrize(
    "text",
    [
        "my bill was $89.99",
        "I paid 75 dollars",
        "the NW-500 is red",
        "3 devices",
        "call our line at 1 800 555 0199",
        "the router is 192.168.1.1",
        "on march 3rd",
        "since 2019",
        "oh no, one of my accounts",
    ],
)
def test_leaves_non_pii_alone(text):
    assert Guard().redact(text).text == text


def test_kept_types_are_recognized_not_removed():
    assert types("card ending in 1111") == [("CARD_LAST4", "1111")]
    assert types("my zip is 60614") == [("ZIP", "60614")]
    assert types("ticket number 48213377") == [("REFERENCE", "48213377")]
    assert Guard().redact("my zip is 60614").text == "my zip is 60614"


def test_nearest_cue_wins_and_specific_cues_outrank_generic():
    assert [t for t, _ in types("account 10000002 and the pin is 4321")] == [
        "ACCOUNT_NUMBER",
        "PIN",
    ]
    assert types("the social on the account is 219099999")[0][0] == "US_SSN"
    assert types("checking account 123456789")[0][0] == "BANK_ACCOUNT"


def test_names_stop_at_ordinary_words():
    g = Guard()
    assert g.redact("I'm calling for my husband kevin, he's out").text == (
        "I'm calling for my husband [PERSON], he's out"
    )
    assert g.redact("hi this is dr. raymond chu calling").text == "hi this is [PERSON] calling"
    assert g.redact("my wife's number is 2025550147").text == "my wife's number is [PHONE]"
    assert g.redact("my name is Dana.").text == "my name is [PERSON]."
