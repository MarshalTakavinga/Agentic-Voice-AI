"""Text embeddings behind one interface.

``HashingEmbedder`` is the default: deterministic, dependency-free (numpy only), and free. It
hashes stemmed words, word pairs and character 4-grams into 384 dimensions, so it captures
morphology and partial-word overlap ("restarting" vs "restart", "NW-500" vs "NW500") but NOT
meaning: it cannot tell that "invoice" and "bill" are related. That is a lexical embedding, and
the README says so. Semantic embedders (sentence-transformers, Bedrock Titan) plug in through
``embeddings_external`` with the same 384-dimension contract, so the pgvector schema does not
change when you swap them.
"""

from __future__ import annotations

import hashlib
from typing import Protocol

import numpy as np

from copilot.text import raw_tokens, tokens

DIM = 384


class Embedder(Protocol):
    name: str
    dim: int
    # Weight of this embedder's ranking in hybrid fusion, relative to lexical search (1.0).
    fusion_weight: float

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return an (n, dim) float32 array of L2-normalized rows."""
        ...


def _bucket(feature: str, dim: int) -> tuple[int, float]:
    h = hashlib.blake2b(feature.encode(), digest_size=8).digest()
    n = int.from_bytes(h, "little")
    return n % dim, (1.0 if (n >> 63) & 1 else -1.0)


class HashingEmbedder:
    name = "hashing-v1"
    # Tuned on the dev half of the question set: 0.0 scored best (0.25-1.0 all lowered recall),
    # because these vectors carry the same lexical evidence BM25 already uses.
    fusion_weight = 0.0

    def __init__(self, dim: int = DIM):
        self.dim = dim

    def _features(self, text: str) -> dict[str, float]:
        feats: dict[str, float] = {}
        toks = tokens(text)
        for t in toks:
            feats[f"w:{t}"] = feats.get(f"w:{t}", 0.0) + 1.0
        for a, b in zip(toks, toks[1:], strict=False):
            feats[f"b:{a} {b}"] = feats.get(f"b:{a} {b}", 0.0) + 0.5
        for w in raw_tokens(text):
            padded = f"<{w.replace('-', '')}>"
            for i in range(len(padded) - 3):
                g = f"c:{padded[i : i + 4]}"
                feats[g] = feats.get(g, 0.0) + 0.25
        return feats

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for feat, weight in self._features(text).items():
                idx, sign = _bucket(feat, self.dim)
                out[row, idx] += sign * (1.0 + np.log(weight)) if weight >= 1 else sign * weight
            norm = float(np.linalg.norm(out[row]))
            if norm > 0:
                out[row] /= norm
        return out


def build_embedder(kind: str, **kwargs: str) -> Embedder:
    if kind == "hashing":
        return HashingEmbedder()
    from copilot import embeddings_external  # optional dependencies

    return embeddings_external.build(kind, **kwargs)
