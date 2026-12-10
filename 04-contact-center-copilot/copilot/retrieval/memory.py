"""In-process hybrid index: BM25 + embedding cosine, fused with reciprocal rank fusion.

Suits a knowledge base of a few thousand articles, which covers most contact centers' curated KBs.
BM25 term statistics (document frequency, average length) are computed over the permitted
articles only, so a restricted article cannot influence how visible ones are scored.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

from copilot.kb import Article
from copilot.retrieval.base import CANDIDATES, Hit, Query, finish, idf_table, rrf
from copilot.text import tokens

K1, B = 1.2, 0.75
EXPANSION_WEIGHT = 0.4
CONTEXT_WEIGHT = 0.6
TITLE_WEIGHT = 2  # title terms count twice


class MemoryIndex:
    name = "memory"

    def __init__(
        self,
        articles: list[Article],
        embedder,
        mode: str = "hybrid",
        vector_weight: float | None = None,
    ):
        if mode not in ("hybrid", "lexical", "vector"):
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode  # lexical/vector exist for the retrieval eval's ablation table
        self.vector_weight = embedder.fusion_weight if vector_weight is None else vector_weight
        self.articles = list(articles)
        self.by_id = {a.id: a for a in self.articles}
        self.embedder = embedder
        self._tf: list[Counter[str]] = []
        self._len: list[int] = []
        self._postings: dict[str, list[int]] = {}
        for i, a in enumerate(self.articles):
            toks = tokens(a.title) * TITLE_WEIGHT + tokens(a.body)
            tf = Counter(toks)
            self._tf.append(tf)
            self._len.append(len(toks))
            for term in tf:
                self._postings.setdefault(term, []).append(i)
        self._matrix = embedder.embed([a.text for a in self.articles])
        self._groups = [frozenset(a.groups) for a in self.articles]
        self._idf: dict[frozenset[str], dict[str, float]] = {}

    def _permitted(self, groups: frozenset[str]) -> list[int]:
        return [i for i, g in enumerate(self._groups) if g & groups]

    def _bm25(self, query: Query, allowed: list[int]) -> dict[int, float]:
        allowed_set = set(allowed)
        n = len(allowed)
        avgdl = sum(self._len[i] for i in allowed) / n
        scores: dict[int, float] = {}
        weighted = (
            [(t, 1.0) for t in query.terms]
            + [(t, CONTEXT_WEIGHT) for t in query.context]
            + [(t, EXPANSION_WEIGHT) for t in query.expanded]
        )
        for term, weight in weighted:
            docs = [i for i in self._postings.get(term, ()) if i in allowed_set]
            if not docs:
                continue
            idf = math.log(1 + (n - len(docs) + 0.5) / (len(docs) + 0.5))
            for i in docs:
                f = self._tf[i][term]
                denom = f + K1 * (1 - B + B * self._len[i] / avgdl)
                scores[i] = scores.get(i, 0.0) + weight * idf * f * (K1 + 1) / denom
        return scores

    def search(self, query: Query, groups: frozenset[str], k: int) -> list[Hit]:
        allowed = self._permitted(groups)
        if not allowed:
            return []
        bm25 = self._bm25(query, allowed)
        sims = self._matrix[allowed] @ query.vector  # only permitted rows are ever scored
        cos = {allowed[j]: float(s) for j, s in enumerate(sims)}
        lex_rank = [self.articles[i].id for i, _ in sorted(bm25.items(), key=lambda kv: -kv[1])]
        vec_order = np.argsort(-sims)[:CANDIDATES]
        vec_rank = [self.articles[allowed[j]].id for j in vec_order]
        if self.mode == "lexical":
            vec_rank = []
        elif self.mode == "vector":
            lex_rank = []
        fused = rrf(lex_rank[:CANDIDATES], vec_rank, self.vector_weight)
        key = frozenset().union(*(self._groups[i] for i in allowed)) & groups
        if key not in self._idf:
            self._idf[key] = idf_table([self.articles[i] for i in allowed])
        return finish(
            query,
            fused,
            self.by_id,
            {self.articles[i].id: s for i, s in bm25.items()},
            {self.articles[i].id: s for i, s in cos.items()},
            k,
            self._idf[key],
            len(allowed),
        )

    def get(self, article_id: str, groups: frozenset[str]) -> Article | None:
        art = self.by_id.get(article_id)
        return art if art is not None and art.visible_to(groups) else None

    def visible(self, groups: frozenset[str]) -> list[Article]:
        return [self.articles[i] for i in self._permitted(groups)]
