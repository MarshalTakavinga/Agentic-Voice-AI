"""PII detectors. Each returns spans with a type, a score and the detector that found it.

Numbers come from ``numbers.digit_runs`` (written or spoken) and are classified by length,
checksum and the words around them. A digit run alone is ambiguous: "4321" is a PIN after "my pin
is", a price after a dollar sign and a model number after "NW-". Context decides, and when a long
number has no telling context it is still redacted as a generic NUMBER: for a contact-center
transcript a missed account number costs more than a redacted order quantity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from piiguard.numbers import ONES, TEENS, TENS, DigitRun, Token, digit_runs

# Entity types. CARD_LAST4 and REFERENCE are recognized so policies can keep them on purpose.
CREDIT_CARD = "CREDIT_CARD"
CARD_LAST4 = "CARD_LAST4"
CVV = "CVV"
CARD_EXPIRY = "CARD_EXPIRY"
US_SSN = "US_SSN"
BANK_ROUTING = "BANK_ROUTING"
BANK_ACCOUNT = "BANK_ACCOUNT"
ACCOUNT_NUMBER = "ACCOUNT_NUMBER"
PIN = "PIN"
OTP = "OTP"
PHONE = "PHONE"
EMAIL = "EMAIL"
DATE_OF_BIRTH = "DATE_OF_BIRTH"
ADDRESS = "ADDRESS"
ZIP = "ZIP"
PERSON = "PERSON"
IP_ADDRESS = "IP_ADDRESS"
NUMBER = "NUMBER"  # long number, no telling context
REFERENCE = "REFERENCE"  # ticket / order / confirmation numbers: not personal data

ENTITY_TYPES = (
    CREDIT_CARD,
    CARD_LAST4,
    CVV,
    CARD_EXPIRY,
    US_SSN,
    BANK_ROUTING,
    BANK_ACCOUNT,
    ACCOUNT_NUMBER,
    PIN,
    OTP,
    PHONE,
    EMAIL,
    DATE_OF_BIRTH,
    ADDRESS,
    ZIP,
    PERSON,
    IP_ADDRESS,
    NUMBER,
    REFERENCE,
)


@dataclass(frozen=True)
class Detection:
    type: str
    start: int
    end: int
    score: float
    detector: str


# ------------------------------------------------------------------ validators
def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def ssn_ok(digits: str) -> bool:
    """SSA rules: area not 000, 666 or 900-999; group not 00; serial not 0000."""
    if len(digits) != 9:
        return False
    area, group, serial = digits[:3], digits[3:5], digits[5:]
    return (
        area not in ("000", "666")
        and not area.startswith("9")
        and group != "00"
        and serial != "0000"
    )


def aba_ok(digits: str) -> bool:
    """ABA routing number checksum (weights 3, 7, 1)."""
    if len(digits) != 9:
        return False
    w = (3, 7, 1) * 3
    return sum(int(d) * k for d, k in zip(digits, w, strict=True)) % 10 == 0


TOLL_FREE = ("800", "833", "844", "855", "866", "877", "888")


def nanp_ok(digits: str) -> bool:
    d = digits[1:] if len(digits) == 11 and digits[0] == "1" else digits
    return len(d) == 10 and d[0] in "23456789" and d[3] in "23456789"


def is_toll_free(digits: str) -> bool:
    d = digits[1:] if len(digits) == 11 else digits
    return d[:3] in TOLL_FREE


# ------------------------------------------------------------------ context
# Cue words looked for in the few words BEFORE a number (and a couple after). Plain words, matched
# on lowercase tokens; multi-word cues are matched as phrases.
CUES: dict[str, tuple[str, ...]] = {
    "card": ("card", "visa", "mastercard", "amex", "discover", "credit", "debit"),
    "last4": ("ending in", "ends in", "ending with", "last four", "last 4"),
    "cvv": (
        "security code",
        "cvv",
        "cvc",
        "csc",
        "three digit code",
        "back of the card",
        "code",
        "digits on the back",
        "on the back",
    ),
    "expiry": ("expires", "expiry", "expiration", "expiring", "exp", "valid thru", "good thru"),
    "ssn": ("social", "ssn", "social security"),
    "routing": ("routing", "aba"),
    "bank": ("checking", "savings", "bank account", "account at"),
    "account": (
        "account",
        "acct",
        "customer number",
        "member number",
        "customer id",
        "account number",
    ),
    "pin": ("pin", "passcode", "pass code", "security pin", "pin number"),
    "otp": (
        "verification code",
        "one time code",
        "one-time code",
        "code we sent",
        "code you sent",
        "text code",
        "otp",
    ),
    "phone": (
        "phone",
        "cell",
        "mobile",
        "call me",
        "reach me",
        "callback",
        "call back",
        "text me",
        "home number",
        "work number",
        "phone number",
    ),
    "dob": ("born", "birth", "birthday", "dob", "date of birth", "birth date"),
    "zip": ("zip", "zip code", "postal", "postcode"),
    "reference": (
        "ticket",
        "order",
        "confirmation",
        "reference",
        "case",
        "tracking",
        "invoice",
        "work order",
        "claim number",
    ),
    "money": ("$", "dollar", "dollars", "bucks", "cents", "usd"),
    "quantity": (
        "times",
        "minutes",
        "hours",
        "days",
        "weeks",
        "months",
        "years",
        "people",
        "devices",
        "mbps",
        "gig",
        "percent",
        "%",
    ),
}
CONTEXT_BEFORE = 7
CONTEXT_AFTER = 3


def _window(tokens: list[Token], run: DigitRun, before: int, after: int) -> tuple[str, str]:
    lo = max(0, run.first_token - before)
    hi = min(len(tokens), run.last_token + 1 + after)
    pre = " ".join(t.low for t in tokens[lo : run.first_token])
    post = " ".join(t.low for t in tokens[run.last_token + 1 : hi])
    return f" {pre} ", f" {post} "


def _has(text: str, cue: str) -> bool:
    words = {"cue": cue}
    if cue in ("$", "%"):
        return cue in text
    return f" {words['cue']} " in text or (cue.isalpha() and f" {cue}s " in text)


def _cue(pre: str, post: str, kind: str, after: bool = False) -> bool:
    hay = pre + (post if after else "")
    return any(_has(hay, c) for c in CUES[kind])


def _nearest_cue(pre: str, kinds: tuple[str, ...]) -> str | None:
    """The cue kind whose phrase ends closest before the number; on a tie the longer phrase
    wins, so "verification code" (OTP) beats the bare "code" (CVV) it contains."""
    best, best_key = None, (-1, 0)
    for kind in kinds:
        for c in CUES[kind]:
            for form in (c, f"{c}s") if c.isalpha() else (c,):
                pos = pre.rfind(f" {form} ") if form not in ("$", "%") else pre.rfind(form)
                if pos < 0:
                    continue
                key = (pos + len(form), len(form))
                if key > best_key:
                    best, best_key = kind, key
    return best


# ------------------------------------------------------------------ numbers
def classify_run(tokens: list[Token], run: DigitRun, text: str) -> Detection | None:
    d = run.digits
    n = len(d)
    pre, post = _window(tokens, run, CONTEXT_BEFORE, CONTEXT_AFTER)
    near = _window(tokens, run, 3, 0)[0]
    span = (run.start, run.end)
    before_char = text[max(0, run.start - 1) : run.start]

    def det(kind: str, score: float, how: str) -> Detection:
        return Detection(kind, span[0], span[1], score, how)

    # Money and quantities are not identifiers.
    if (
        before_char == "$"
        or _cue(near, "", "money")
        or (n <= 4 and _cue("", post, "quantity", after=True) and not run.spoken)
    ):
        return None
    # The nearest cue word wins when several appear ("my account number, the pin is 4321").
    # "card" is not in this list: it only qualifies long numbers, so "the cvv on the back of the
    # card is 468" is decided by "cvv".
    nearest = _nearest_cue(
        pre,
        (
            "reference",
            "last4",
            "cvv",
            "expiry",
            "pin",
            "otp",
            "ssn",
            "routing",
            "bank",
            "account",
            "phone",
            "zip",
            "dob",
        ),
    )
    if nearest == "reference" and n >= 5:
        return det(REFERENCE, 0.6, "number+context")
    # A social security cue anywhere in the window outranks generic ones ("the social on the
    # account is ..."), as long as the number has an SSN's shape.
    if _cue(pre, "", "ssn") and ((n == 9 and ssn_ok(d)) or (n == 4 and nearest != "pin")):
        return det(US_SSN, 0.9, "ssn-context")

    if 13 <= n <= 19:
        if luhn_ok(d):
            return det(CREDIT_CARD, 0.99, "luhn")
        if _cue(pre, post, "card", after=True):
            # A misheard digit breaks the checksum but it is still a card number being read.
            return det(CREDIT_CARD, 0.8, "card-context")
        return det(NUMBER, 0.6, "long-number")
    if nearest == "last4" and n == 4:
        return det(CARD_LAST4, 0.9, "last4-context")
    if nearest == "cvv" and n in (3, 4):
        return det(CVV, 0.95, "cvv-context")
    if nearest == "expiry" and n in (3, 4, 6):
        return det(CARD_EXPIRY, 0.9, "expiry-context")
    if nearest == "pin" and 4 <= n <= 8:
        return det(PIN, 0.95, "pin-context")
    if nearest == "otp" and 4 <= n <= 8:
        return det(OTP, 0.9, "otp-context")
    if n == 9:
        if nearest == "routing" and aba_ok(d):
            return det(BANK_ROUTING, 0.95, "aba+context")
        if nearest == "ssn" or (run.dashed and run.grouped == (3, 2, 4)):
            if ssn_ok(d):
                return det(US_SSN, 0.95 if nearest == "ssn" else 0.85, "ssn")
            if nearest == "ssn":
                return det(US_SSN, 0.7, "ssn-context")
    if nearest == "ssn" and n in (4, 9):  # "last four of my social"
        return det(US_SSN, 0.8, "ssn-context")
    if nearest == "bank" and 6 <= n <= 17:
        return det(BANK_ACCOUNT, 0.85, "bank-context")
    if nearest == "account" and n >= 5:
        if _cue(pre, "", "bank") and 6 <= n <= 17:  # "checking account 123..."
            return det(BANK_ACCOUNT, 0.85, "bank-context")
        return det(ACCOUNT_NUMBER, 0.9, "account-context")
    if n in (10, 11) and nanp_ok(d):
        if is_toll_free(d):
            return None  # a business line, not personal data
        return det(PHONE, 0.9 if nearest == "phone" else 0.75, "nanp")
    if n == 7 and nearest == "phone":
        return det(PHONE, 0.8, "phone-context")
    if nearest == "zip" and n in (5, 9):
        return det(ZIP, 0.9, "zip-context")
    if n == 9 and run.grouped == (5, 4):
        return det(ZIP, 0.6, "zip+4")
    if n >= 7:
        return det(NUMBER, 0.6, "long-number")
    return None


# ------------------------------------------------------------------ emails
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_TLDS = "com|net|org|edu|gov|io|co|us|info|biz|me|ca|uk"
_SPOKEN_EMAIL = re.compile(
    rf"\b[a-z0-9]+(?:\s+(?:dot|underscore|dash|hyphen)\s+[a-z0-9]+)*\s+at\s+"
    rf"[a-z0-9]+(?:\s+dot\s+[a-z0-9]+)*\s+dot\s+(?:{_TLDS})\b",
    re.I,
)


def emails(text: str) -> list[Detection]:
    found = [Detection(EMAIL, m.start(), m.end(), 0.99, "email") for m in _EMAIL.finditer(text)]
    found += [
        Detection(EMAIL, m.start(), m.end(), 0.9, "spoken-email")
        for m in _SPOKEN_EMAIL.finditer(text)
    ]
    return found


# ------------------------------------------------------------------ addresses
STREET_SUFFIX = (
    "street|st|avenue|ave|road|rd|lane|ln|drive|dr|boulevard|blvd|court|ct|way|place|pl|"
    "terrace|circle|cir|parkway|pkwy|highway|hwy|trail|loop|square"
)
_SUFFIX = re.compile(rf"^(?:{STREET_SUFFIX})$", re.I)
_UNIT = re.compile(r"\s*,?\s*(?:apt|apartment|unit|suite|ste|#)\.?\s*[a-z0-9]+\b", re.I)


def addresses(text: str, tokens: list[Token], runs: list[DigitRun]) -> list[Detection]:
    """House number (written or spoken) followed within four words by a street suffix."""
    found = []
    for run in runs:
        if len(run.digits) > 6:
            continue
        j = run.last_token + 1
        words = 0
        while j < len(tokens) and words < 5:
            tok = tokens[j]
            if not tok.text.isalpha():
                break
            if _SUFFIX.match(tok.text) and words >= 1:
                end = tok.end
                if end < len(text) and text[end] == ".":
                    end += 1
                unit = _UNIT.match(text, end)
                if unit:
                    end = unit.end()
                found.append(Detection(ADDRESS, run.start, end, 0.85, "street-address"))
                break
            words += 1
            j += 1
    return found


# ------------------------------------------------------------------ dates of birth
MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|"
    "december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_ORD = (
    "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|"
    "thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|twentieth|"
    "twenty[- ](?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)|thirtieth|"
    "thirty[- ]first"
)
_NUMWORD = "|".join([*ONES, *TEENS, *TENS, "hundred", "thousand", "oh"])
_YEAR_SPOKEN = rf"(?:(?:{_NUMWORD})(?:[- ](?:{_NUMWORD})){{1,4}})"
_DATE = re.compile(
    rf"\b(?:\d{{1,2}}[/-]\d{{1,2}}[/-](?:\d{{4}}|\d{{2}})"
    rf"|(?:{MONTHS})\.?\s+(?:\d{{1,2}}(?:st|nd|rd|th)?|{_ORD})(?:,?\s+(?:of\s+)?(?:\d{{4}}|{_YEAR_SPOKEN}))?"
    rf"|(?:\d{{1,2}}(?:st|nd|rd|th)?|the\s+(?:{_ORD}))\s+of\s+(?:{MONTHS})(?:,?\s+(?:\d{{4}}|{_YEAR_SPOKEN}))?)\b",
    re.I,
)


def birth_dates(text: str) -> list[Detection]:
    found = []
    low = text.lower()
    for m in _DATE.finditer(text):
        pre = low[max(0, m.start() - 45) : m.start()]
        if any(c in pre for c in ("born", "birth", "dob", "birthday")):
            found.append(Detection(DATE_OF_BIRTH, m.start(), m.end(), 0.9, "date+context"))
    return found


# ------------------------------------------------------------------ card expiry (MM/YY)
_EXPIRY = re.compile(r"\b(0?[1-9]|1[0-2])\s?/\s?(\d{2}|20\d{2})\b")


def expiry_dates(text: str) -> list[Detection]:
    found = []
    low = text.lower()
    for m in _EXPIRY.finditer(text):
        pre = f" {low[max(0, m.start() - 40) : m.start()]} "
        if any(_has(pre, c) for c in CUES["expiry"]):
            found.append(Detection(CARD_EXPIRY, m.start(), m.end(), 0.9, "expiry-date"))
    return found


# ------------------------------------------------------------------ IP addresses
_IP = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")


def _private_ip(ip: str) -> bool:
    a, b = (int(x) for x in ip.split(".")[:2])
    return a in (10, 127) or (a == 172 and 16 <= b <= 31) or (a, b) in ((192, 168), (169, 254))


def ip_addresses(text: str) -> list[Detection]:
    """Public IPv4 addresses. Private and loopback ranges (a home router's 192.168.1.1)
    identify no one and are left alone."""
    return [
        Detection(IP_ADDRESS, m.start(), m.end(), 0.9, "ipv4")
        for m in _IP.finditer(text)
        if not _private_ip(m.group(0))
    ]


# ------------------------------------------------------------------ names (rules)
_RELATION = r"(?:wife|husband|son|daughter|mother|father|mom|dad|partner|sister|brother)"
_NAME_INTRO = re.compile(
    r"\b(?:my name is|my name's|name is|this is|i'?m calling for|calling on behalf of|"
    r"it'?s under|(?:account|it) is under|under the name|name on the account is|"
    r"(?:under|in) my " + _RELATION + r"'s name,?|"
    r"account holder is|speaking with|my " + _RELATION + r"(?: is|'s)?)"
    r"\s+(?:my\s+" + _RELATION + r"(?:'s)?(?:\s+name)?,?\s+)?"
    r"((?:(?:dr|mr|mrs|ms|miss|prof)\.?\s+)?(?:[a-z][a-z'-]+)(?:\s+[a-z][a-z'-]+){0,2})",
    re.I,
)
_NOT_NAMES = frozenset(
    """a an the calling about from with and but so because i'm im is it its my your his her their
    our going trying having just really very not here there calling regarding following still
    sorry happy glad hoping wondering looking interested ready able unable new old good fine
    okay ok yes no well also actually basically currently already gonna wanna number phone
    email account cell name address card pin birthday social she he they who on in at""".split()
)


def names_by_rule(text: str) -> list[Detection]:
    """Introductions like "my name is dana whitfield": works on lowercase ASR text."""
    found = []
    for m in _NAME_INTRO.finditer(text):
        words = list(re.finditer(r"[A-Za-z][A-Za-z'-]*\.?", m.group(1)))
        keep = []
        for w in words:
            word = w.group(0).rstrip(".")
            base = word.lower().split("'")[0]  # "she's" -> "she"
            if word.lower() in _NOT_NAMES or base in _NOT_NAMES or base in ONES:
                break
            keep.append(w)
        if keep:
            end = m.start(1) + keep[-1].end()
            if text[end - 1] == "." and keep[-1].group(0).rstrip(".").lower() not in _TITLES:
                end -= 1  # a sentence-final period is not part of the name
            found.append(Detection(PERSON, m.start(1), end, 0.75, "name-intro"))
    return found


_TITLES = {"dr", "mr", "mrs", "ms", "prof"}


def number_detections(text: str) -> tuple[list[Token], list[DigitRun], list[Detection]]:
    tokens, runs = digit_runs(text)
    found = [d for d in (classify_run(tokens, r, text) for r in runs) if d is not None]
    return tokens, runs, found
