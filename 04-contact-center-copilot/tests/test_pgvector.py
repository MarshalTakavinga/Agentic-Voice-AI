"""PostgreSQL + pgvector store. Runs when COPILOT_TEST_PG_DSN points at a database with the vector
extension available (CI: pgvector/pgvector:pg16 service container)."""

import pytest

from copilot.evals.retrieval import evaluate, load_questions
from copilot.evals.run import ROOT
from copilot.retrieval.base import make_query
from copilot.retrieval.pgvector import PgVectorIndex, _tsquery
from tests.conftest import PG_DSN

pytestmark = pytest.mark.skipif(not PG_DSN, reason="COPILOT_TEST_PG_DSN not set")
TIER1 = frozenset({"tier1"})
ALL = frozenset({"tier1", "billing", "tech", "retention", "supervisor"})


@pytest.fixture(scope="module")
def pg(articles, embedder):
    ix = PgVectorIndex(PG_DSN, embedder)
    ix.load(articles)
    ix.load(articles)  # idempotent upsert
    return ix


def test_search_and_permissions_in_sql(pg, embedder, articles):
    q = make_query("credit limit for billing specialists", embedder)
    assert pg.search(q, ALL, 3)[0].article.slug == "credit-limits"
    assert all(h.article.visible_to(TIER1) for h in pg.search(q, TIER1, 20))
    restricted = next(a for a in articles if a.slug == "credit-limits")
    assert pg.get(restricted.id, TIER1) is None
    assert pg.get(restricted.id, ALL).body == restricted.body
    assert len(pg.visible(TIER1)) == sum(a.visible_to(TIER1) for a in articles)


def test_retrieval_eval_on_pgvector(pg, embedder):
    r = evaluate(pg, embedder, load_questions(ROOT / "evals" / "questions.jsonl"))
    assert r["leaks"] == [] and r["leak_probes"] > 0
    assert r["by_kind"]["lexical"]["recall@5"] >= 0.94


def test_tsquery_only_plain_words(embedder):
    q = make_query("NW-500 light; DROP TABLE kb_articles --", embedder)
    assert all(part.isalnum() for part in _tsquery(q).split(" | "))
    assert _tsquery(make_query("??", embedder)) == ""
