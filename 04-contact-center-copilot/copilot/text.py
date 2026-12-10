"""Tokenizing, light stemming, and contact-center query expansion.

Product codes stay whole ("NW-500" is the token "nw-500", plus "nw" and "500") so a question about
one gateway model does not match every other model's article equally.

The thesaurus maps the words callers use to the words articles use ("box" to "gateway", "bill" to
"statement"). It is small, general contact-center vocabulary, and expanded terms count for less
than the caller's own words. The retrieval eval reports results with and without it.
"""

from __future__ import annotations

import re

_STOPWORDS_TEXT = """
    a about after again all am an and any are as at be been before being but by can could did
    do does doing don for from get got had has have having he her here him his how i if in
    into is it its it's just me more my no not now of off on once only or other our out over
    own same she should so some still such than that the their them then there these they this
    those to too under until up very was we were what when where which while who why will with
    would you your yours im i'm ive i've thing things really like know want need says said say
    tell keep keeps going one also even hi hello hey since morning please t s m d re ll ve isn
    doesn won didn can't isn't won't
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())

_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")

# caller word -> article words. Both sides are stemmed before use (see stem()).
THESAURUS: dict[str, tuple[str, ...]] = {
    "box": ("gateway", "router", "ont"),
    "modem": ("gateway", "router"),
    "router": ("gateway",),
    "wifi": ("wi-fi", "wireless"),
    "wireless": ("wi-fi",),
    "internet": ("connection", "service"),
    "bill": ("statement", "charge", "fee"),
    "statement": ("bill",),
    "charge": ("fee",),
    "money": ("credit", "refund"),
    "back": ("refund", "credit"),
    "cost": ("price", "fee"),
    "pay": ("payment", "price"),
    "paying": ("price",),
    "cancel": ("cancellation", "terminat"),
    "leave": ("cancel", "retention"),
    "stop": ("cancel", "pause"),
    "tech": ("technician",),
    "guy": ("technician",),
    "someone": ("technician",),
    "installer": ("technician", "installation"),
    "appointment": ("visit", "window"),
    "down": ("outage",),
    "out": ("outage",),
    "slow": ("speed",),
    "crawling": ("slow", "speed"),
    "lag": ("latency", "ping"),
    "wipe": ("factory", "reset"),
    "code": ("password", "pin"),
    "light": ("status",),
    "blinking": ("light", "status"),
    "phone": ("voice",),
    "landline": ("voice", "phone"),
    "house": ("home",),
    "number": ("port",),
    "message": ("voicemail",),
    "late": ("past", "due"),
    "discount": ("offer", "promot"),
    "deal": ("promot", "term"),
    "price": ("cost",),
    "cheaper": ("discount", "low-incom"),
    "move": ("relocat", "address"),
    "address": ("move",),
    "fiber": ("optical",),
    "signal": ("optical", "light"),
    "camera": ("doorbell", "monitor"),
    "puck": ("satellite", "mesh"),
    "extend": ("mesh", "satellite"),
    "upgrad": ("change",),
    "dead": ("fail",),
    "silent": ("dial", "tone"),
    "scream": ("abusive",),
    "police": ("law", "subpoena"),
    "sms": ("text",),
}

_SUFFIXES = ("ations", "ation", "ings", "ing", "edly", "ed", "es", "ly", "s")


def stem(word: str) -> str:
    """Very light suffix stripping: enough to join outage/outages and restart/restarting."""
    if len(word) <= 3 or not word.isalpha():
        return word
    for suf in _SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            word = word[: -len(suf)]
            break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    if word.endswith("ll") and len(word) > 5:  # cancellation -> cancell -> cancel
        word = word[:-1]
    return word


_STEMMED_THESAURUS: dict[str, tuple[str, ...]] = {}


def _thesaurus() -> dict[str, tuple[str, ...]]:
    # Keys are written as plain words above and looked up by their stem.
    if not _STEMMED_THESAURUS:
        for key, syns in THESAURUS.items():
            k = stem(key)
            _STEMMED_THESAURUS[k] = tuple(dict.fromkeys(_STEMMED_THESAURUS.get(k, ()) + syns))
    return _STEMMED_THESAURUS


def raw_tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower().replace("wi-fi", "wifi"))


def tokens(text: str) -> list[str]:
    """Content tokens, stemmed. Compound codes also yield their parts."""
    out: list[str] = []
    for tok in raw_tokens(text):
        if tok in STOPWORDS:
            continue
        if "-" in tok or "." in tok:
            out.append(tok)
            out.extend(p for p in re.split(r"[-.]", tok) if p and p not in STOPWORDS)
        else:
            out.append(stem(tok))
    return out


def expand(query_tokens: list[str]) -> list[str]:
    """Thesaurus terms for the query that the query does not already contain."""
    have = set(query_tokens)
    extra: list[str] = []
    for tok in query_tokens:
        for syn in _thesaurus().get(tok, ()):
            s = syn if "-" in syn else stem(syn)
            if s not in have and s not in extra:
                extra.append(s)
    return extra
