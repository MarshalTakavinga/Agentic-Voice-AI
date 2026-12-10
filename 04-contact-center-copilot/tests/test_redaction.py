from copilot.observability import redact
from copilot.redaction import luhn_ok, mask


def test_card_numbers_are_removed_entirely():
    assert mask("card 4111 1111 1111 1111 exp 03") == "card [CARD] exp 03"
    assert mask("4111-1111-1111-1111") == "[CARD]"
    assert mask("5555555555554444") == "[CARD]"


def test_long_numbers_keep_only_last_four():
    assert mask("account 10000002 please") == "account [NUM ••0002] please"
    assert mask("call me at 202 555 0147") == "call me at [NUM ••0147]"
    assert mask("1234567890123456") == "[NUM ••3456]"  # 16 digits that fail Luhn


def test_ssn_and_email():
    assert mask("ssn 123-45-6789") == "ssn [SSN]"
    assert mask("mail dana.w@example.com now") == "mail [EMAIL @example.com] now"


def test_short_numbers_and_codes_survive():
    text = "ZIP 73301, $45 plan, NW-500, 15 seconds, CUST-10000002"
    assert mask(text) == text


def test_luhn():
    assert luhn_ok("4111111111111111")
    assert not luhn_ok("4111111111111112")


def test_log_redaction():
    out = redact({"text": "anything", "detail": "acct 10000002", "n": ["4111111111111111"]})
    assert out == {"text": "[REDACTED]", "detail": "acct [NUM ••0002]", "n": ["[CARD]"]}
    assert redact(5) == 5
