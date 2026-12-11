"""Corpus evaluation: per-type recall and precision, leaks, and comparison configurations.

Scoring is about what a reader of the redacted text could still see:

* A sensitive span is CAUGHT when at least 90% of its non-space characters are replaced. Its type
  is CORRECT when a covering redaction has the same type (a card redacted as a generic NUMBER is
  caught, which is what matters for privacy, but the type is wrong).
* A redaction is a FALSE POSITIVE when less than half of it overlaps any sensitive span, or when it
  redacts a hard negative (a ZIP, a card's last 4, a ticket number, a toll-free line).
* LEAKED characters are sensitive characters left readable, summed over the corpus.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "evals" / "corpus"

Redactor = Callable[[str], list[tuple[str, int, int]]]  # text -> [(type, start, end)] redacted


def load(split: str) -> list[dict]:
    with (CORPUS / f"{split}.jsonl").open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def guard_redactor(guard) -> Redactor:
    def run(text: str) -> list[tuple[str, int, int]]:
        return [(e.type, e.start, e.end) for e in guard.redact(text).entities if e.action != "keep"]

    return run


def _chars(text: str, start: int, end: int) -> set[int]:
    return {i for i in range(start, end) if not text[i].isspace()}


def evaluate(redactor: Redactor, rows: list[dict]) -> dict:
    per: dict[str, dict[str, int]] = {}
    fp = negatives_hit = negatives = predicted = 0
    leaked = sensitive_chars = 0
    misses: list[dict] = []
    false_pos: list[dict] = []
    t0 = time.perf_counter()
    outputs = [redactor(r["text"]) for r in rows]
    elapsed = time.perf_counter() - t0
    for row, preds in zip(rows, outputs, strict=True):
        text = row["text"]
        covered = set().union(*(_chars(text, s, e) for _, s, e in preds)) if preds else set()
        sens = [e for e in row["entities"] if e["sensitive"]]
        sens_chars = (
            set().union(*(_chars(text, e["start"], e["end"]) for e in sens)) if sens else set()
        )
        negs = [e for e in row["entities"] if not e["sensitive"]]
        neg_chars = (
            set().union(*(_chars(text, e["start"], e["end"]) for e in negs)) if negs else set()
        )
        for e in row["entities"]:
            chars = _chars(text, e["start"], e["end"])
            if not e["sensitive"]:
                negatives += 1
                negatives_hit += bool(chars & covered)
                continue
            m = per.setdefault(e["type"], {"n": 0, "caught": 0, "typed": 0, "fp": 0, "pred": 0})
            m["n"] += 1
            share = len(chars & covered) / len(chars) if chars else 1.0
            sensitive_chars += len(chars)
            leaked += len(chars - covered)
            if share >= 0.9:
                m["caught"] += 1
                if any(t == e["type"] and s < e["end"] and en > e["start"] for t, s, en in preds):
                    m["typed"] += 1
            else:
                misses.append(
                    {
                        "id": row["id"],
                        "type": e["type"],
                        "text": text,
                        "span": text[e["start"] : e["end"]],
                        "covered": round(share, 2),
                    }
                )
        for t, s, en in preds:
            predicted += 1
            chars = _chars(text, s, en)
            per.setdefault(t, {"n": 0, "caught": 0, "typed": 0, "fp": 0, "pred": 0})["pred"] += 1
            if chars and len(chars & sens_chars) / len(chars) < 0.5:
                # each wrong redaction counts once: on a hard negative, or on unlabeled text
                fp += 1
                per[t]["fp"] += 1
                false_pos.append(
                    {
                        "id": row["id"],
                        "kind": "negative" if chars & neg_chars else "unlabeled",
                        "type": t,
                        "text": text,
                        "span": text[s:en],
                    }
                )
    caught = sum(m["caught"] for m in per.values())
    total = sum(m["n"] for m in per.values())
    by_type = {}
    for t, m in sorted(per.items()):
        if m["n"] == 0 and m["pred"] == 0:
            continue
        by_type[t] = {
            "n": m["n"],
            "recall": round(m["caught"] / m["n"], 4) if m["n"] else None,
            "type_accuracy": round(m["typed"] / m["caught"], 4) if m["caught"] else None,
            "predicted": m["pred"],
            "precision": round(1 - m["fp"] / m["pred"], 4) if m["pred"] else None,
        }
    return {
        "utterances": len(rows),
        "sensitive_spans": total,
        "recall": round(caught / total, 4) if total else None,
        "precision": round(1 - fp / predicted, 4) if predicted else None,
        "false_positives": fp,
        "hard_negatives": negatives,
        "hard_negatives_redacted": negatives_hit,
        "leaked_char_rate": round(leaked / sensitive_chars, 5) if sensitive_chars else 0.0,
        "utterances_per_second": round(len(rows) / elapsed, 1) if elapsed else None,
        "by_type": by_type,
        "misses": misses,
        "false_positive_examples": false_pos,
    }


_MARK = re.compile(r"\[\[(\w+):(.+?)\]\]|\{\{(\w+):(.+?)\}\}")


def load_challenge(path: Path | None = None) -> list[dict]:
    """Parse the hand-written challenge set: [[TYPE:text]] sensitive, {{TYPE:text}} negative."""
    path = path or ROOT / "evals" / "challenge" / "challenge.txt"
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip() or line.startswith("#"):
            continue
        text, ents, pos = "", [], 0
        for m in _MARK.finditer(line):
            text += line[pos : m.start()]
            kind, value = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            ents.append(
                {
                    "type": kind,
                    "start": len(text),
                    "end": len(text) + len(value),
                    "sensitive": bool(m.group(1)),
                }
            )
            text += value
            pos = m.end()
        text += line[pos:]
        rows.append(
            {"id": f"challenge-{n:03d}", "template": "challenge", "text": text, "entities": ents}
        )
    return rows
