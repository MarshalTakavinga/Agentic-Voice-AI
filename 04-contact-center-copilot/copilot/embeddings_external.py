"""Semantic embedders that need optional packages and outside services.

Status: NOT VALIDATED. These adapters are written to each library's documented API but have not
been run in this repository's build environment, which cannot reach model hubs or AWS. They are
excluded from coverage and labeled in the README. Both produce 384-dimension vectors so the
pgvector schema is unchanged.
"""

from __future__ import annotations

import json

import numpy as np


class SentenceTransformerEmbedder:
    dim = 384
    fusion_weight = 1.0  # untuned default; re-run the dev-split sweep before relying on it

    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer  # pip install ".[st]"

        self.name = f"st:{model}"
        self._model = SentenceTransformer(model)

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = self._model.encode(texts, normalize_embeddings=True)
        return np.asarray(vecs, dtype=np.float32)


class BedrockTitanEmbedder:
    dim = 384
    fusion_weight = 1.0  # untuned default; re-run the dev-split sweep before relying on it

    def __init__(self, model: str, region: str):
        import boto3  # pip install ".[bedrock]"

        self.name = f"bedrock:{model}"
        self._model = model
        self._client = boto3.client("bedrock-runtime", region_name=region)

    def embed(self, texts: list[str]) -> np.ndarray:
        rows = []
        for text in texts:
            body = json.dumps({"inputText": text, "dimensions": self.dim, "normalize": True})
            resp = self._client.invoke_model(modelId=self._model, body=body)
            rows.append(json.loads(resp["body"].read())["embedding"])
        return np.asarray(rows, dtype=np.float32)


def build(kind: str, **kwargs: str):
    if kind == "sentence_transformers":
        return SentenceTransformerEmbedder(kwargs["st_model"])
    if kind == "bedrock_titan":
        return BedrockTitanEmbedder(kwargs["bedrock_embed_model"], kwargs["aws_region"])
    raise ValueError(f"unknown embedder {kind!r}")
