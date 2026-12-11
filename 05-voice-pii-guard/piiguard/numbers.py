"""Find digit sequences however they were written or spoken, keeping their place in the text.

Callers read numbers aloud, and speech recognition writes them every way imaginable:

    4111 1111 1111 1111       4111-1111-1111-1111        four one one one one one ...
    two oh two five five five oh one four seven          double five, triple seven
    forty one eleven          4 1 one 1 (mixed)          uh, um and dashes in between

``digit_runs`` turns all of these into a plain digit string plus the exact character span in the
ORIGINAL text, so redaction removes what was actually said rather than a normalized copy.

Rules that keep ordinary speech out:
* a spoken run needs at least two number words, so "one of my accounts" is not a number;
* "oh" and "o" count as zero inside a run or before another digit, never alone ("oh no");
* fillers (uh, um) and separators (space, dash, comma, period, "dash") may sit between digits,
  but any other word ends the run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ONES = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
ZERO_LETTERS = {"oh": "0", "o": "0"}
TEENS = {
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
}
TENS = {
    "twenty": "2",
    "thirty": "3",
    "forty": "4",
    "fifty": "5",
    "sixty": "6",
    "seventy": "7",
    "eighty": "8",
    "ninety": "9",
}
REPEAT = {"double": 2, "triple": 3}
FILLERS = {"uh", "um", "er", "erm", "uhm", "hmm"}
SEPARATOR_WORDS = {"dash", "hyphen"}

_TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?|\d+|[^\sA-Za-z\d]")
_SEPARATOR_PUNCT = {"-", ",", ".", "(", ")"}  # "(312) 555-0142"


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int

    @property
    def low(self) -> str:
        return self.text.lower()


@dataclass(frozen=True)
class DigitRun:
    digits: str
    start: int  # character offsets into the original text
    end: int
    first_token: int  # index into the token list
    last_token: int
    spoken: bool  # contains at least one word-form digit
    grouped: tuple[int, ...]  # lengths of written digit groups, e.g. (3, 2, 4) for 123-45-6789
    dashed: bool  # written groups separated by "-"


def tokenize(text: str) -> list[Token]:
    return [Token(m.group(0), m.start(), m.end()) for m in _TOKEN.finditer(text)]


def _digit_value(tokens: list[Token], i: int, in_run: bool) -> tuple[str, int] | None:
    """Digits for the token(s) starting at i, and how many tokens they consumed."""
    t = tokens[i].low
    if tokens[i].text.isdigit():
        return tokens[i].text, 1
    if t in ONES:
        return ONES[t], 1
    if t in ZERO_LETTERS:
        # "oh" is zero inside a number, or at its start when a digit follows ("oh three ...");
        # never alone ("oh no")
        if in_run:
            return "0", 1
        nxt = i + 1
        if nxt < len(tokens) and (
            tokens[nxt].text.isdigit()
            or tokens[nxt].low in ONES
            or tokens[nxt].low in TEENS
            or tokens[nxt].low in TENS
            or tokens[nxt].low in ZERO_LETTERS
            or tokens[nxt].low in REPEAT
        ):
            return "0", 1
        return None
    if t in TEENS:
        return TEENS[t], 1
    if t in TENS:
        nxt = _next_word(tokens, i)
        if nxt is not None and tokens[nxt].low in ONES and tokens[nxt].low != "zero":
            # "forty one" -> 41; a hyphen between ("forty-one") is allowed
            return TENS[t] + ONES[tokens[nxt].low], nxt - i + 1
        return TENS[t] + "0", 1
    if t in REPEAT:
        nxt = _next_word(tokens, i)
        if nxt is not None and (
            tokens[nxt].low in ONES
            or tokens[nxt].low in ZERO_LETTERS
            or (tokens[nxt].text.isdigit() and len(tokens[nxt].text) == 1)
        ):
            d = ONES.get(tokens[nxt].low) or ZERO_LETTERS.get(tokens[nxt].low) or tokens[nxt].text
            return d * REPEAT[t], nxt - i + 1
    return None


def _next_word(tokens: list[Token], i: int) -> int | None:
    j = i + 1
    if j < len(tokens) and tokens[j].text == "-":
        j += 1
    return j if j < len(tokens) else None


def _is_gap(tok: Token) -> bool:
    return tok.text in _SEPARATOR_PUNCT or tok.low in FILLERS or tok.low in SEPARATOR_WORDS


def digit_runs(text: str, tokens: list[Token] | None = None) -> tuple[list[Token], list[DigitRun]]:
    tokens = tokens if tokens is not None else tokenize(text)
    runs: list[DigitRun] = []
    i = 0
    n = len(tokens)
    while i < n:
        first = _digit_value(tokens, i, in_run=False)
        if first is None:
            i += 1
            continue
        digits = [first[0]]
        count = first[1]  # word tokens consumed: "forty two" counts as two
        spoken = not tokens[i].text.isdigit()
        groups = [len(first[0])] if tokens[i].text.isdigit() else []
        dashed = False
        start_tok = i
        last_tok = i + first[1] - 1
        j = i + first[1]
        while j < n:
            # allow gaps (separators, fillers) only if a digit follows them
            k = j
            saw_dash = False
            while k < n and _is_gap(tokens[k]):
                saw_dash = saw_dash or tokens[k].text == "-" or tokens[k].low in SEPARATOR_WORDS
                k += 1
            if k >= n:
                break
            # a "." directly between two written numbers is a decimal point, not a separator
            if (
                k == j + 1
                and tokens[j].text == "."
                and tokens[k].text.isdigit()
                and tokens[last_tok].text.isdigit()
                and tokens[j].start == tokens[last_tok].end
            ):
                break
            val = _digit_value(tokens, k, in_run=True)
            if val is None:
                break
            digits.append(val[0])
            count += val[1]
            if tokens[k].text.isdigit():
                groups.append(len(val[0]))
                dashed = dashed or saw_dash
            else:
                spoken = True
            last_tok = k + val[1] - 1
            j = k + val[1]
        joined = "".join(digits)
        if count >= 2 or (count == 1 and tokens[start_tok].text.isdigit()):
            runs.append(
                DigitRun(
                    digits=joined,
                    start=tokens[start_tok].start,
                    end=tokens[last_tok].end,
                    first_token=start_tok,
                    last_token=last_tok,
                    spoken=spoken,
                    grouped=tuple(groups) if not spoken else (),
                    dashed=dashed and not spoken,
                )
            )
        i = last_tok + 1
    return tokens, runs
