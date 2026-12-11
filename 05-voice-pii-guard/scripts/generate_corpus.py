"""Generate the labeled synthetic corpus: contact-center utterances with PII in every form.

Each line of evals/corpus/{dev,test}.jsonl is {"id", "template", "text", "entities": [{"type",
"start", "end", "sensitive"}]}. Values are synthetic (Luhn-valid test-range cards, SSA-valid but
random SSNs, 555 phone exchanges, example.com-style domains) and rendered the ways callers say them
and ASR writes them: grouped, dashed, spoken digit by digit, with "oh", "double"/"triple", pairs
("forty one eleven"), fillers, and lowercase without punctuation.

Split: every third template is TEST-ONLY, so the test split contains sentence shapes the engine
was never tuned on, not just new values. Hard negatives (prices, model numbers, toll-free lines,
ticket numbers, plain dates) are labeled with sensitive=false: redacting them is a false positive.

Run:  python scripts/generate_corpus.py
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
TENS = {
    2: "twenty",
    3: "thirty",
    4: "forty",
    5: "fifty",
    6: "sixty",
    7: "seventy",
    8: "eighty",
    9: "ninety",
}
TEENS = [
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
FIRST = [
    "dana",
    "marcus",
    "priya",
    "jamal",
    "elena",
    "tomas",
    "aisha",
    "kevin",
    "grace",
    "luis",
    "fatima",
    "owen",
    "mei",
    "andre",
    "sofia",
    "darnell",
    "hannah",
    "ravi",
    "chloe",
    "ibrahim",
]
LAST = [
    "whitfield",
    "okonkwo",
    "castillo",
    "nguyen",
    "brennan",
    "patel",
    "kowalski",
    "abara",
    "lindqvist",
    "moreno",
    "haddad",
    "fischer",
    "yamamoto",
    "delacroix",
    "osei",
    "harper",
]
STREETS = [
    "maple",
    "oak",
    "cedar",
    "lincoln",
    "harbor",
    "willow",
    "sunset",
    "river",
    "pine",
    "chestnut",
    "highland",
    "meadow",
]
SUFFIXES = ["street", "avenue", "road", "lane", "drive", "court", "boulevard", "way", "place"]
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
ORDINALS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
    "twentieth",
    "twenty first",
    "twenty second",
    "twenty third",
    "twenty fourth",
    "twenty fifth",
    "twenty sixth",
    "twenty seventh",
    "twenty eighth",
]
DOMAINS = ["gmail", "yahoo", "outlook", "example", "proton", "icloud"]
SENSITIVE = {
    "CREDIT_CARD",
    "CVV",
    "CARD_EXPIRY",
    "US_SSN",
    "BANK_ROUTING",
    "BANK_ACCOUNT",
    "ACCOUNT_NUMBER",
    "PIN",
    "OTP",
    "PHONE",
    "EMAIL",
    "DATE_OF_BIRTH",
    "ADDRESS",
    "PERSON",
}


# ------------------------------------------------------------------ values
def luhn_complete(prefix: str, length: int, r: random.Random) -> str:
    body = prefix + "".join(str(r.randint(0, 9)) for _ in range(length - len(prefix) - 1))
    for check in "0123456789":
        cand = body + check
        total = 0
        for i, ch in enumerate(reversed(cand)):
            d = int(ch)
            if i % 2 == 1:
                d = d * 2 - 9 if d > 4 else d * 2
            total += d
        if total % 10 == 0:
            return cand
    raise AssertionError("unreachable")


def card(r):
    prefix, length = r.choice(
        [("4", 16), ("51", 16), ("55", 16), ("34", 15), ("37", 15), ("6011", 16)]
    )
    return luhn_complete(prefix, length, r)


def ssn(r):
    while True:
        area = r.randint(1, 899)
        if area != 666:
            return f"{area:03d}{r.randint(1, 99):02d}{r.randint(1, 9999):04d}"


def phone(r):
    while True:  # personal numbers: never a toll-free area code
        area = f"{r.randint(2, 9)}{r.randint(0, 9)}{r.randint(0, 9)}"
        if area not in ("800", "833", "844", "855", "866", "877", "888"):
            return f"{area}555{r.randint(0, 9999):04d}"


def routing(r):
    body = [r.randint(0, 9) for _ in range(8)]
    w = (3, 7, 1, 3, 7, 1, 3, 7)
    s = sum(d * k for d, k in zip(body, w, strict=True))
    return "".join(map(str, body)) + str((10 - s % 10) % 10)


VALUES = {
    "CREDIT_CARD": card,
    "US_SSN": ssn,
    "PHONE": phone,
    "ACCOUNT_NUMBER": lambda r: f"1000{r.randint(0, 9999):04d}",
    "PIN": lambda r: f"{r.randint(0, 9999):04d}",
    "CVV": lambda r: f"{r.randint(100, 999)}",
    "CARD_EXPIRY": lambda r: f"{r.randint(1, 12):02d}{r.randint(27, 32)}",
    "OTP": lambda r: f"{r.randint(0, 999999):06d}",
    "BANK_ROUTING": routing,
    "BANK_ACCOUNT": lambda r: "".join(str(r.randint(0, 9)) for _ in range(r.randint(8, 12))),
    "ZIP": lambda r: f"{r.randint(10000, 99950)}",
    "CARD_LAST4": lambda r: f"{r.randint(0, 9999):04d}",
    "SSN_LAST4": lambda r: f"{r.randint(1, 9999):04d}",
    "REFERENCE": lambda r: f"{r.randint(10000000, 99999999)}",
    "TOLL_FREE": lambda r: r.choice(["800", "888", "877", "866"]) + f"555{r.randint(0, 9999):04d}",
}


# ------------------------------------------------------------------ renderings
def spoken_digit(d: str, r) -> str:
    return "oh" if d == "0" and r.random() < 0.5 else WORDS[int(d)]


def spoken_digits(s: str, r, fillers: bool = True) -> str:
    out, i = [], 0
    while i < len(s):
        run = 1
        while i + run < len(s) and s[i + run] == s[i] and run < 3:
            run += 1
        if run >= 2 and r.random() < 0.3:
            out.append(("double " if run == 2 else "triple ") + spoken_digit(s[i], r))
            i += run
            continue
        out.append(spoken_digit(s[i], r))
        i += 1
        if fillers and i < len(s) and r.random() < 0.04:
            out.append(r.choice(["uh", "um"]))
    return " ".join(out)


def pair_words(two: str) -> str:
    n = int(two)
    if two[0] == "0":
        return f"oh {WORDS[n]}"
    if n < 10:
        return WORDS[n]
    if n < 20:
        return TEENS[n - 10]
    return TENS[n // 10] + ("" if n % 10 == 0 else f" {WORDS[n % 10]}")


def groups(s: str, sizes: list[int]) -> list[str]:
    out, i = [], 0
    for k in sizes:
        out.append(s[i : i + k])
        i += k
    if i < len(s):
        out.append(s[i:])
    return out


def group_sizes(kind: str, s: str) -> list[int]:
    if kind == "CREDIT_CARD":
        return [4, 6, 5] if len(s) == 15 else [4, 4, 4, 4]
    if kind == "US_SSN":
        return [3, 2, 4]
    if kind in ("PHONE", "TOLL_FREE"):
        return [3, 3, 4]
    return [len(s)]


def render_number(kind: str, s: str, r) -> str:
    style = r.choices(
        ["plain", "grouped", "dashed", "spoken", "pairs", "mixed"], weights=[2, 3, 2, 5, 1, 1]
    )[0]
    parts = groups(s, group_sizes(kind, s))
    if style == "plain":
        return s
    if style == "grouped":
        return " ".join(parts)
    if style == "dashed":
        return "-".join(parts)
    if style == "pairs" and all(len(p) % 2 == 0 for p in parts):
        return ", ".join(
            " ".join(pair_words(p[i : i + 2]) for i in range(0, len(p), 2)) for p in parts
        )
    if style == "mixed":
        return " ".join(p if r.random() < 0.5 else spoken_digits(p, r, False) for p in parts)
    sep = r.choice([" ", ", ", " "])
    return sep.join(spoken_digits(p, r) for p in parts)


def render_expiry(s: str, r) -> str:
    mm, yy = s[:2], s[2:]
    style = r.choice(["slash", "spoken", "plain"])
    if style == "slash":
        return f"{mm}/{yy}"
    if style == "plain":
        return f"{mm}{yy}"
    return f"{pair_words(mm)} {pair_words(yy)}"


def render_email(r) -> tuple[str, str]:
    first, last, dom = r.choice(FIRST), r.choice(LAST), r.choice(DOMAINS)
    tld = r.choice(["com", "net", "org"])
    if r.random() < 0.5:
        return f"{first}.{last}@{dom}.{tld}", "written"
    sep = r.choice([" dot ", " underscore ", ""])
    user = f"{first}{sep}{last}" if sep else f"{first}{last}"
    return f"{user} at {dom} dot {tld}", "spoken"


def render_dob(r) -> str:
    m, d, y = r.randint(1, 12), r.randint(1, 28), r.randint(1945, 2004)
    style = r.choice(["slash", "month", "spoken"])
    if style == "slash":
        return f"{m:02d}/{d:02d}/{y}"
    if style == "month":
        return f"{MONTHS[m - 1]} {d}, {y}"
    yy = str(y)
    return f"{MONTHS[m - 1]} {ORDINALS[d - 1]} {pair_words(yy[:2])} {pair_words(yy[2:])}"


def render_address(r) -> str:
    num = str(r.randint(2, 9999))
    number = (
        num
        if r.random() < 0.5
        else " ".join(
            pair_words(num[i : i + 2]) if len(num) % 2 == 0 else spoken_digit(num[i], r)
            for i in range(0, len(num), 2 if len(num) % 2 == 0 else 1)
        )
    )
    unit = f" apartment {r.randint(1, 40)}{r.choice(['', 'b', 'c'])}" if r.random() < 0.3 else ""
    return f"{number} {r.choice(STREETS)} {r.choice(SUFFIXES)}{unit}"


def render(kind: str, r) -> str:
    if kind == "EMAIL":
        return render_email(r)[0]
    if kind == "PERSON":
        return f"{r.choice(FIRST)} {r.choice(LAST)}" if r.random() < 0.8 else r.choice(FIRST)
    if kind == "ADDRESS":
        return render_address(r)
    if kind == "DATE_OF_BIRTH":
        return render_dob(r)
    if kind == "CARD_EXPIRY":
        return render_expiry(VALUES[kind](r), r)
    if kind in ("ZIP", "CARD_LAST4", "SSN_LAST4", "PIN", "CVV", "OTP"):
        s = VALUES[kind](r)
        return s if r.random() < 0.4 else spoken_digits(s, r, False)
    return render_number(kind, VALUES[kind](r), r)


# ------------------------------------------------------------------ templates
# {SLOT} = entity; {SLOT:neg} = labeled but not sensitive (a hard negative)
TEMPLATES = [
    "my card number is {CREDIT_CARD}",
    "sure, it's a visa, {CREDIT_CARD}",
    "okay the card is {CREDIT_CARD} and it expires {CARD_EXPIRY}",
    "you can put it on my mastercard {CREDIT_CARD}",
    "the number on the front is {CREDIT_CARD}, security code {CVV}",
    "um let me read it to you {CREDIT_CARD}",
    "the cvv on the back of the card is {CVV}",
    "expiration date is {CARD_EXPIRY}",
    "use my debit card please, it's {CREDIT_CARD}",
    "can you charge the card ending in {CARD_LAST4:neg}",
    "my social is {US_SSN}",
    "social security number {US_SSN}",
    "the last four of my social are {SSN_LAST4}",
    "you want my ssn? it's {US_SSN}",
    "you can call me back at {PHONE}",
    "my cell is {PHONE}",
    "best number to reach me is {PHONE}",
    "text me at {PHONE} when the technician is on the way",
    "my phone number is {PHONE} and my email is {EMAIL}",
    "my email is {EMAIL}",
    "send the receipt to {EMAIL} please",
    "it's {EMAIL}, all lowercase",
    "my account number is {ACCOUNT_NUMBER}",
    "account {ACCOUNT_NUMBER}, pin {PIN}",
    "the account is {ACCOUNT_NUMBER} and the pin is {PIN}",
    "my pin is {PIN}",
    "the passcode is {PIN} I think",
    "the code you sent me is {OTP}",
    "verification code {OTP}",
    "routing number {BANK_ROUTING} and the checking account is {BANK_ACCOUNT}",
    "pay it from my savings account {BANK_ACCOUNT}",
    "my name is {PERSON}",
    "this is {PERSON} calling about my bill",
    "the account is under {PERSON}",
    "I'm calling for my husband {PERSON}",
    "name on the account is {PERSON}",
    "I live at {ADDRESS}",
    "the service address is {ADDRESS}",
    "send the technician to {ADDRESS}",
    "we're moving to {ADDRESS} next month",
    "my date of birth is {DATE_OF_BIRTH}",
    "I was born on {DATE_OF_BIRTH}",
    "birthday is {DATE_OF_BIRTH}",
    "my zip is {ZIP:neg} and my account number is {ACCOUNT_NUMBER}",
    "the zip code is {ZIP:neg}",
    "my ticket number is {REFERENCE:neg}",
    "I have a confirmation number, {REFERENCE:neg}",
    "the support line on my bill says {TOLL_FREE:neg}",
    "I called {TOLL_FREE:neg} yesterday and they hung up",
    "hi, my name is {PERSON} and my account is {ACCOUNT_NUMBER}",
    "can you confirm the card on file, it ends in {CARD_LAST4:neg}",
    "my wife's number is {PHONE}",
    "work order {REFERENCE:neg} was supposed to be today",
    "put my new email {EMAIL} on the account",
    "okay my card {CREDIT_CARD} expiration {CARD_EXPIRY} code {CVV}",
    "I'm at {ADDRESS}, zip {ZIP:neg}",
    "reach me on my mobile {PHONE}",
    "the social on the account is {US_SSN}",
    "my member number is {ACCOUNT_NUMBER}",
    "my daughter is {PERSON}, she's an authorized user",
]
NEGATIVES = [
    "my bill was $89.99 this month",
    "I've been paying seventy five dollars for three months",
    "the NW-500 light is red",
    "I'm on the Fiber 1 Gig plan, 1000 Mbps",
    "I have about 12 devices on the wifi",
    "the technician came on march 3rd at 2:30",
    "I've been a customer since 2019",
    "oh no, one of my accounts got locked",
    "can you double check that for me",
    "it drops every 5 minutes or so",
    "one or two times a day",
    "my router is the NW-700, firmware version 2.4",
    "the outage started around 9 this morning",
    "I'm paying 45 dollars, it used to be 40",
    "I got a 20 percent discount last year",
    "channel 11 on the 2.4 GHz band",
    "the speed test shows 480 down and 470 up",
    "it's been out for two days now",
    "number two on the menu didn't work",
    "I pressed 1 and then 3",
    "in 2024 we upgraded to 500",
    "I'm 34 years old",
]


def fill(template: str, r) -> tuple[str, list[dict]]:
    text, ents, pos = "", [], 0
    for m in re.finditer(r"\{(\w+)(:neg)?\}", template):
        text += template[pos : m.start()]
        kind, neg = m.group(1), bool(m.group(2))
        value = render(kind, r)
        label = {"TOLL_FREE": "PHONE", "SSN_LAST4": "US_SSN"}.get(kind, kind)
        ents.append(
            {
                "type": label,
                "start": len(text),
                "end": len(text) + len(value),
                "sensitive": not neg and label in SENSITIVE,
            }
        )
        text += value
        pos = m.end()
    text += template[pos:]
    return text, ents


def asr_style(text: str, ents: list[dict]) -> tuple[str, list[dict]]:
    """Lowercase and drop punctuation like many ASR outputs, keeping labels aligned."""
    keep = [ch.isalnum() or ch.isspace() or ch in "'@.-/" for ch in text]
    new, mapping = [], []
    for i, ch in enumerate(text):
        mapping.append(len(new))
        if keep[i]:
            new.append(ch.lower())
    mapping.append(len(new))
    out = "".join(new)
    fixed = [{**e, "start": mapping[e["start"]], "end": mapping[e["end"]]} for e in ents]
    return out, fixed


def build(split: str, n: int, seed: int) -> list[dict]:
    r = random.Random(seed)
    test_ids = {i for i in range(len(TEMPLATES)) if i % 3 == 2}
    pool = [i for i in range(len(TEMPLATES)) if (i in test_ids) == (split == "test")]
    neg_pool = [i for i in range(len(NEGATIVES)) if (i % 3 == 2) == (split == "test")]
    rows = []
    for k in range(n):
        if r.random() < 0.18:
            i = r.choice(neg_pool)
            text, ents, tid = NEGATIVES[i], [], f"neg{i:02d}"
        else:
            i = r.choice(pool)
            text, ents = fill(TEMPLATES[i], r)
            tid = f"t{i:02d}"
        if r.random() < 0.5:
            text, ents = asr_style(text, ents)
        rows.append({"id": f"{split}-{k:04d}", "template": tid, "text": text, "entities": ents})
    return rows


def main() -> None:
    out = ROOT / "evals" / "corpus"
    out.mkdir(parents=True, exist_ok=True)
    for split, n, seed in (("dev", 1200, 11), ("test", 1200, 23)):
        rows = build(split, n, seed)
        with (out / f"{split}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        ents = sum(len(r["entities"]) for r in rows)
        sens = sum(e["sensitive"] for r in rows for e in r["entities"])
        print(f"{split}: {len(rows)} utterances, {ents} labeled spans ({sens} sensitive)")


if __name__ == "__main__":
    main()
