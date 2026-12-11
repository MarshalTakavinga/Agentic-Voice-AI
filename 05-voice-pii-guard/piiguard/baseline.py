"""Microsoft Presidio as a comparison baseline (``pip install ".[baseline]"`` plus a spaCy model).

Run with its default recognizers and score threshold, so the comparison shows what a team gets
out of the box. Two variants are scored: every entity Presidio reports, and the same without
DATE_TIME (which Presidio applies to many plain numbers, inflating its false positives).
"""

from __future__ import annotations

from piiguard.evals import Redactor

TYPE_MAP = {
    "CREDIT_CARD": "CREDIT_CARD",
    "US_SSN": "US_SSN",
    "PHONE_NUMBER": "PHONE",
    "EMAIL_ADDRESS": "EMAIL",
    "PERSON": "PERSON",
    "US_BANK_NUMBER": "BANK_ACCOUNT",
    "IP_ADDRESS": "IP_ADDRESS",
    "LOCATION": "ADDRESS",
    "DATE_TIME": "DATE_OF_BIRTH",
}


def presidio_redactor(model: str = "en_core_web_sm", skip: tuple[str, ...] = ()) -> Redactor:
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider

    nlp = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": model}],
        }
    ).create_engine()
    analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])

    def run(text: str) -> list[tuple[str, int, int]]:
        return [
            (TYPE_MAP.get(r.entity_type, r.entity_type), r.start, r.end)
            for r in analyzer.analyze(text, language="en")
            if r.entity_type not in skip
        ]

    return run
