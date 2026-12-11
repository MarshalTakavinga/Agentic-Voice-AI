"""Optional person-name detection with a spaCy model (``pip install ".[ner]"`` plus a model).

The rule-based detector catches introductions ("my name is ..."), which is how names usually come
up on support calls and works on lowercase ASR text. spaCy adds names mentioned any other way, but
statistical NER is weaker on lowercase, unpunctuated transcripts; the eval reports both.
"""

from __future__ import annotations

from piiguard.detect import PERSON, Detection

DEFAULT_MODEL = "en_core_web_sm"


class SpacyNames:
    def __init__(self, model: str = DEFAULT_MODEL, min_chars: int = 3):
        import spacy  # optional dependency

        self.model = model
        self.min_chars = min_chars
        self._nlp = spacy.load(model, disable=["lemmatizer", "textcat"])

    def detect(self, text: str) -> list[Detection]:
        doc = self._nlp(text)
        return [
            Detection(PERSON, ent.start_char, ent.end_char, 0.7, f"spacy:{self.model}")
            for ent in doc.ents
            if ent.label_ == "PERSON"
            and len(ent.text.strip()) >= self.min_chars
            and not any(ch.isdigit() for ch in ent.text)
        ]


def load(model: str = DEFAULT_MODEL) -> SpacyNames | None:
    """The detector, or None if spaCy or the model isn't installed."""
    try:
        return SpacyNames(model)
    except (ImportError, OSError):
        return None
