"""PostgreSQL + pgvector store: vector search and full-text search, both permission-filtered in SQL.

The ACL filter (``groups && %s``) is part of each query's WHERE clause, so PostgreSQL never ranks
an article the agent cannot read. The two rankings are fused with reciprocal rank fusion in Python,
the same way the in-memory store fuses its own.

Validated: CI runs the retrieval eval against this store on a pgvector/pgvector:pg16 service
container; locally it was run against PostgreSQL 16 with pgvector 0.8.1.
"""

from __future__ import annotations

import re

from copilot.kb import Article
from copilot.retrieval.base import CANDIDATES, Hit, Query, finish, idf_table, rrf

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS kb_articles (
    id        text PRIMARY KEY,
    slug      text NOT NULL UNIQUE,
    title     text NOT NULL,
    category  text NOT NULL,
    groups    text[] NOT NULL,
    actions   text[] NOT NULL DEFAULT '{{}}',
    updated   text NOT NULL,
    body      text NOT NULL,
    embedding vector({dim}) NOT NULL,
    tsv       tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('english', title), 'A') ||
                setweight(to_tsvector('english', body), 'B')) STORED
);
CREATE INDEX IF NOT EXISTS kb_articles_groups ON kb_articles USING gin (groups);
CREATE INDEX IF NOT EXISTS kb_articles_tsv ON kb_articles USING gin (tsv);
CREATE INDEX IF NOT EXISTS kb_articles_embedding ON kb_articles
    USING hnsw (embedding vector_cosine_ops);
"""

# Every statement is a complete literal with %s parameters; nothing is formatted into SQL.
UPSERT = """
INSERT INTO kb_articles (id, slug, title, category, groups, actions, updated, body, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (id) DO UPDATE SET
    slug = EXCLUDED.slug, title = EXCLUDED.title, category = EXCLUDED.category,
    groups = EXCLUDED.groups, actions = EXCLUDED.actions, updated = EXCLUDED.updated,
    body = EXCLUDED.body, embedding = EXCLUDED.embedding
"""
VECTOR_SEARCH = """
SELECT id, slug, title, category, groups, actions, updated, body,
       1 - (embedding <=> %s::vector)
FROM kb_articles
WHERE groups && %s
ORDER BY embedding <=> %s::vector
LIMIT %s
"""
TEXT_SEARCH = """
SELECT id, slug, title, category, groups, actions, updated, body, ts_rank_cd(tsv, q)
FROM kb_articles, to_tsquery('english', %s) q
WHERE groups && %s AND tsv @@ q
ORDER BY ts_rank_cd(tsv, q) DESC, id
LIMIT %s
"""
GET = """
SELECT id, slug, title, category, groups, actions, updated, body
FROM kb_articles WHERE id = %s AND groups && %s
"""
VISIBLE = """
SELECT id, slug, title, category, groups, actions, updated, body
FROM kb_articles WHERE groups && %s ORDER BY id
"""
_WORD = re.compile(r"^[a-z0-9]+$")


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def _tsquery(query: Query) -> str:
    # OR of the caller's terms and expansions; websearch/plainto would AND them, which is too
    # strict for spoken questions. Only plain words reach the query string.
    words = [
        w
        for t in [*query.terms, *query.context, *query.expanded]
        for w in t.split("-")
        if _WORD.match(w)
    ]
    return " | ".join(dict.fromkeys(words))


def _article(row) -> Article:
    return Article(
        id=row[0],
        slug=row[1],
        title=row[2],
        category=row[3],
        groups=list(row[4]),
        actions=list(row[5]),
        updated=row[6],
        body=row[7],
    )


class PgVectorIndex:
    name = "pgvector"

    def __init__(self, dsn: str, embedder, connect=None):
        if connect is None:
            import psycopg  # pip install ".[pg]"

            connect = psycopg.connect
        self._connect = connect
        self.dsn = dsn
        self.embedder = embedder
        self._idf: dict[frozenset[str], tuple[dict[str, float], int]] = {}

    def _conn(self):
        return self._connect(self.dsn, autocommit=True)

    def load(self, articles: list[Article]) -> None:
        vectors = self.embedder.embed([a.text for a in articles])
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(SCHEMA.format(dim=self.embedder.dim))
            rows = [
                (a.id, a.slug, a.title, a.category, a.groups, a.actions, a.updated, a.body, _vec(v))
                for a, v in zip(articles, vectors, strict=True)
            ]
            cur.executemany(UPSERT, rows)
        self._idf.clear()

    def search(self, query: Query, groups: frozenset[str], k: int) -> list[Hit]:
        g = sorted(groups)
        qv = _vec(query.vector)
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(VECTOR_SEARCH, (qv, g, qv, CANDIDATES))
            vec_rows = cur.fetchall()
            lex_rows = []
            tsq = _tsquery(query)
            if tsq:
                cur.execute(TEXT_SEARCH, (tsq, g, CANDIDATES))
                lex_rows = cur.fetchall()
        arts = {r[0]: _article(r) for r in [*vec_rows, *lex_rows]}
        cosine = {r[0]: float(r[8]) for r in vec_rows}
        lexical = {r[0]: float(r[8]) for r in lex_rows}
        fused = rrf([r[0] for r in lex_rows], [r[0] for r in vec_rows], self.embedder.fusion_weight)
        if groups not in self._idf:
            visible = self.visible(groups)
            self._idf[groups] = (idf_table(visible), len(visible))
        idf, n = self._idf[groups]
        return finish(query, fused, arts, lexical, cosine, k, idf, n)

    def get(self, article_id: str, groups: frozenset[str]) -> Article | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(GET, (article_id, sorted(groups)))
            row = cur.fetchone()
        return _article(row) if row else None

    def visible(self, groups: frozenset[str]) -> list[Article]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(VISIBLE, (sorted(groups),))
            return [_article(r) for r in cur.fetchall()]
