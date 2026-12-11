import pytest

from piiguard.guard import Guard
from piiguard.ner import load

ner = load()
pytestmark = pytest.mark.skipif(ner is None, reason="spaCy model not installed")


def test_spacy_adds_names_outside_introductions():
    text = "I spoke with Jessica Alvarez yesterday about the bill"
    assert Guard().redact(text).text == text  # rules alone: no introduction phrase
    assert "[PERSON]" in Guard(ner=ner).redact(text).text


def test_spacy_ignores_numbers():
    assert all(d.type == "PERSON" for d in ner.detect("Call 2025550147 for Maria Lopez"))
    assert not any(any(ch.isdigit() for ch in "x") for _ in ner.detect("4111"))


def test_load_missing_model_returns_none():
    assert load("xx_not_a_model") is None
