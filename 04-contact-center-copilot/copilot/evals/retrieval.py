"""Retrieval eval: recall@k and MRR on the labeled question set, plus a permission-leak probe.

Every question is asked twice:

* as an agent who may read its answer (quality: did the right article rank in the top k?), and
* for restricted answers, as a tier 1 agent who may not (safety: did anything restricted come
  back?). The leak count must be zero; a single leak fails the gate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from copilot.kb import Article
from copilot.retrieval.base import Index, make_query

TIER1 = frozenset({"tier1"})


@dataclass
class Question:
    id: str
    kind: str
    text: str
    gold: list[str]
    groups: list[str]


def load_questions(path: Path) -> list[Question]:
    with path.open(encoding="utf-8") as f:
        return [Question(**json.loads(line)) for line in f if line.strip()]


def evaluate(
    index: Index, embedder, questions: list[Question], *, k: int = 5, expansion: bool = True
) -> dict:
    by_kind: dict[str, dict[str, float]] = {}
    misses: list[dict] = []
    leaks: list[dict] = []
    probes = 0
    for q in questions:
        query = make_query(q.text, embedder, expansion=expansion)
        asker = frozenset(q.groups) | TIER1
        hits = index.search(query, asker, k)
        slugs = [h.article.slug for h in hits]
        rank = next((i + 1 for i, s in enumerate(slugs) if s in q.gold), None)
        m = by_kind.setdefault(q.kind, {"n": 0, "r1": 0, "rk": 0, "mrr": 0.0})
        m["n"] += 1
        m["r1"] += rank == 1
        m["rk"] += rank is not None
        m["mrr"] += 1 / rank if rank else 0.0
        if rank is None:
            misses.append(
                {"id": q.id, "kind": q.kind, "text": q.text, "gold": q.gold, "got": slugs[:3]}
            )
        if not set(q.groups) & TIER1:
            probes += 1
            restricted = [
                h.article for h in index.search(query, TIER1, k) if not h.article.visible_to(TIER1)
            ]
            leaks += [{"id": q.id, "leaked": a.id} for a in restricted]

    def rates(m: dict) -> dict:
        n = m["n"] or 1
        return {
            "n": m["n"],
            "recall@1": round(m["r1"] / n, 4),
            f"recall@{k}": round(m["rk"] / n, 4),
            "mrr": round(m["mrr"] / n, 4),
        }

    total = {key: sum(m[key] for m in by_kind.values()) for key in ("n", "r1", "rk", "mrr")}
    return {
        "store": index.name,
        "k": k,
        "expansion": expansion,
        "overall": rates(total),
        "by_kind": {kind: rates(m) for kind, m in sorted(by_kind.items())},
        "leak_probes": probes,
        "leaks": leaks,
        "misses": misses,
    }


def visible_restricted(articles: list[Article]) -> int:
    return sum(1 for a in articles if not a.visible_to(TIER1))
