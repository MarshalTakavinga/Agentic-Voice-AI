"""Retrieval contracts shared by every store.

Permission model: a caller's agent groups are resolved server-side from their API key, never taken
from the request. Every store filters to articles visible to those groups BEFORE scoring, so a
restricted article cannot appear in results, cannot shift another article's rank, and (in the
in-memory store) does not even contribute to the term statistics used for scoring.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from copilot.kb import Article
from copilot.text import expand, tokens

RRF_K = 60  # standard reciprocal-rank-fusion constant
CANDIDATES = 50  # per ranker, before fusion


@dataclass(frozen=True)
class Query:
    text: str
    terms: list[str]  # the caller's own content terms
    expanded: list[str]  # thesaurus additions, weighted lower
    vector: np.ndarray = field(repr=False, compare=False)
    context: list[str] = field(default_factory=list)  # entities carried from earlier turns


@dataclass
class Hit:
    article: Article
    score: float  # fused (RRF) score, for ordering only
    lexical: float  # BM25 (memory) or ts_rank (pgvector); comparable only within one store
    cosine: float
    coverage: float  # evidence from the caller's own words: saturating sum of matched-term IDF
    title_match: float  # share of the article title's terms the caller used
    confidence: float  # 0..1, used to decide whether to suggest at all
    matched: list[str] = field(default_factory=list)


class Index(Protocol):
    name: str

    def search(self, query: Query, groups: frozenset[str], k: int) -> list[Hit]: ...

    def get(self, article_id: str, groups: frozenset[str]) -> Article | None: ...

    def visible(self, groups: frozenset[str]) -> list[Article]: ...


def make_query(
    text: str, embedder, *, expansion: bool = True, context: list[str] | tuple[str, ...] = ()
) -> Query:
    """``context`` (e.g. a device named earlier in the call) helps ranking but never counts
    toward confidence: only the caller's latest words can make the copilot confident."""
    terms = list(dict.fromkeys(tokens(text)))
    ctx = [t for t in dict.fromkeys(tokens(" ".join(context))) if t not in terms]
    extra = [t for t in (expand(terms) if expansion else []) if t not in ctx]
    vec = embedder.embed([" ".join([text, *context, *extra])])[0]
    return Query(text=text, terms=terms, expanded=extra, vector=vec, context=ctx)


def idf_table(articles: list[Article]) -> dict[str, float]:
    """Smoothed IDF over the given (permitted) articles."""
    df: dict[str, int] = {}
    for a in articles:
        for t in set(tokens(a.text)):
            df[t] = df.get(t, 0) + 1
    n = len(articles)
    return {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}


def unseen_idf(n: int) -> float:
    """IDF for a term no permitted article contains: maximally specific."""
    return math.log(1 + (n + 0.5) / 0.5)


def rrf(lexical: list[str], vector: list[str], vector_weight: float) -> dict[str, float]:
    """Weighted reciprocal rank fusion. The vector weight comes from the embedder (see
    ``Embedder.fusion_weight``): 0 for the lexical hashing embedder, which the dev split showed
    adds no ranking signal over BM25, so its cosine only breaks ties and feeds confidence."""
    fused: dict[str, float] = {}
    for ranking, weight in ((lexical, 1.0), (vector, vector_weight)):
        for rank, key in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + weight / (RRF_K + rank + 1)
    return fused


# Confidence = how much specific evidence the caller's own words give for this article.
# * evidence: 1 - exp(-sum(IDF of matched caller terms) / EVIDENCE_SCALE). An absolute amount,
#   not a ratio, so a long spoken sentence full of filler is not penalized for its length.
# * title_match: articles are titled by topic, so matching the title is strong evidence.
# * cosine: a small contribution from the embedding (scaled so 0.5 counts fully).
# Weights were set by inspection of the dev question split; the threshold that turns confidence
# into "suggest or stay quiet" is calibrated separately (see config.min_confidence).
EVIDENCE_SCALE = 8.0
W_EVIDENCE, W_TITLE, W_COSINE = 0.45, 0.35, 0.20


def finish(
    query: Query,
    fused: dict[str, float],
    articles: dict[str, Article],
    lexical: dict[str, float],
    cosine: dict[str, float],
    k: int,
    idf: dict[str, float],
    n_permitted: int,
) -> list[Hit]:
    hits: list[Hit] = []
    qterms = set(query.terms)
    default = unseen_idf(n_permitted)
    order = sorted(fused.items(), key=lambda kv: (-kv[1], -cosine.get(kv[0], 0.0), kv[0]))
    for aid, score in order[:k]:
        art = articles[aid]
        doc_terms = set(tokens(art.text))
        title_terms = set(tokens(art.title))
        matched = sorted(qterms & doc_terms)
        evidence = 1 - math.exp(-sum(idf.get(t, default) for t in matched) / EVIDENCE_SCALE)
        title = len(qterms & title_terms) / len(title_terms) if title_terms else 0.0
        cos = max(0.0, cosine.get(aid, 0.0))
        conf = W_EVIDENCE * evidence + W_TITLE * title + W_COSINE * min(1.0, cos / 0.5)
        hits.append(
            Hit(
                article=art,
                score=score,
                lexical=lexical.get(aid, 0.0),
                cosine=cos,
                coverage=round(evidence, 4),
                title_match=round(title, 4),
                confidence=round(conf, 4),
                matched=matched,
            )
        )
    return hits
