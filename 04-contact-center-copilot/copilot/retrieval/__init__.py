"""Permission-aware hybrid retrieval over the knowledge base."""

from __future__ import annotations

from copilot.config import Settings
from copilot.embeddings import build_embedder
from copilot.kb import load_articles
from copilot.retrieval.base import Hit, Index, Query, make_query
from copilot.retrieval.memory import MemoryIndex

__all__ = ["Hit", "Index", "Query", "MemoryIndex", "build_index", "make_query"]


def build_index(settings: Settings) -> Index:
    embedder = build_embedder(
        settings.embedder,
        st_model=settings.st_model,
        bedrock_embed_model=settings.bedrock_embed_model,
        aws_region=settings.aws_region,
    )
    articles = load_articles(settings.data_dir)
    if settings.store == "pgvector":
        from copilot.retrieval.pgvector import PgVectorIndex

        index = PgVectorIndex(settings.pg_dsn.get_secret_value(), embedder)
        index.load(articles)
        return index
    return MemoryIndex(articles, embedder)
