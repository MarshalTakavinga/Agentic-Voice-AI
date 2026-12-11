import logging

from piiguard.middleware import (
    RedactingFilter,
    guard_tool,
    redact_messages,
    redact_payload,
    structlog_processor,
)


def test_payloads():
    out = redact_payload(
        {
            "note": "call 2025550147",
            "pin": "4321",
            "nested": [{"card": "4111 1111 1111 1111"}, ("ok", 10000002)],
            "n": 5,
            "flag": True,
        }
    )
    assert out == {
        "note": "call [PHONE]",
        "pin": "[REDACTED]",
        "nested": [{"card": "[CREDIT_CARD]"}, ("ok", "[NUMBER]")],
        "n": 5,
        "flag": True,
    }
    deep = current = {}
    for _ in range(60):
        current["x"] = {}
        current = current["x"]
    assert "[TOO_DEEP]" in str(redact_payload(deep))


def test_llm_messages_both_shapes():
    msgs = [
        {"role": "user", "content": "my ssn is 219-09-9999"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "card 4111111111111111"},
                {"type": "image", "source": {"data": "abc"}},
            ],
        },
    ]
    out = redact_messages(msgs)
    assert out[0]["content"] == "my ssn is [US_SSN]"
    assert out[1]["content"][0]["text"] == "card [CREDIT_CARD]"
    assert out[1]["content"][1] == {"type": "image", "source": {"data": "abc"}}
    assert msgs[0]["content"] == "my ssn is 219-09-9999"  # input not mutated


def test_tool_output_is_redacted():
    @guard_tool()
    def lookup(account):
        return {"name": "my name is dana whitfield", "phone": "2025550147"}

    assert lookup("x") == {"name": "my name is [PERSON]", "phone": "[PHONE]"}
    assert lookup.__name__ == "lookup"


def test_logging_filter(caplog):
    logger = logging.getLogger("piiguard-test")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="piiguard-test"):
        logger.info(
            "customer said %s",
            "my card is 4111 1111 1111 1111",
            extra={"caller": "2025550147", "api_key": "sk-123"},
        )
    rec = caplog.records[-1]
    assert rec.getMessage() == "customer said my card is [CREDIT_CARD]"
    assert rec.caller == "[PHONE]" and rec.api_key == "[REDACTED]"


def test_structlog_processor():
    import structlog

    out = []
    structlog.configure(
        processors=[structlog_processor(), lambda _l, _m, e: out.append(e) or ""],
        logger_factory=structlog.ReturnLoggerFactory(),
    )
    structlog.get_logger().info("turn", text="pin is 4321", token="abc")
    structlog.reset_defaults()
    assert out[0]["text"] == "pin is [PIN]" and out[0]["token"] == "[REDACTED]"
