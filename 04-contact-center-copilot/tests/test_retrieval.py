import pytest

from copilot.embeddings import HashingEmbedder
from copilot.kb import Article
from copilot.retrieval.base import make_query, rrf
from copilot.retrieval.memory import MemoryIndex

TIER1 = frozenset({"tier1"})
ALL = frozenset({"tier1", "billing", "tech", "retention", "supervisor"})


def art(i, title, body, groups=("tier1",), actions=()):
    return Article(
        id=f"KB-{i}",
        slug=f"s{i}",
        title=title,
        category="c",
        groups=list(groups),
        actions=list(actions),
        updated="2026-01-01",
        body=body,
    )


def test_restricted_articles_never_returned(index, embedder, articles):
    q = make_query("credit limit for billing specialists", embedder)
    assert any(not h.article.visible_to(TIER1) for h in index.search(q, ALL, 5))
    for h in index.search(q, TIER1, 20):
        assert h.article.visible_to(TIER1)
    restricted = next(a for a in articles if not a.visible_to(TIER1))
    assert index.get(restricted.id, TIER1) is None
    assert index.get(restricted.id, ALL).id == restricted.id
    assert all(a.visible_to(TIER1) for a in index.visible(TIER1))


def test_restricted_articles_do_not_change_visible_scores():
    e = HashingEmbedder()
    public = art(1, "Router lights", "The status light turns red when offline.")
    other = art(2, "Plans", "Fiber plans and prices.")
    secret = art(3, "Red light escalation", "red red red red internal procedure", ("tech",))
    q = make_query("red light", e)
    with_secret = MemoryIndex([public, other, secret], e).search(q, TIER1, 5)
    without = MemoryIndex([public, other], e).search(q, TIER1, 5)
    assert [(h.article.id, h.lexical, h.confidence) for h in with_secret] == [
        (h.article.id, h.lexical, h.confidence) for h in without
    ]


def test_no_groups_no_results(index, embedder):
    assert index.search(make_query("anything at all", embedder), frozenset(), 5) == []
    assert index.search(make_query("anything", embedder), frozenset({"nobody"}), 5) == []


def test_context_terms_help_ranking_but_not_confidence(index, embedder):
    plain = index.search(make_query("the light is red", embedder), TIER1, 5)
    ctx = index.search(make_query("the light is red", embedder, context=["NW-500"]), TIER1, 5)
    assert ctx[0].article.slug == "nw-500-status-lights"
    assert plain[0].article.slug != "nw-500-status-lights"
    # confidence only counts the caller's own words
    q = make_query("the light is red", embedder, context=["NW-500"])
    assert "nw-500" in q.context and "nw-500" not in q.terms


def test_confidence_separates_on_and_off_topic(index, embedder):
    on = index.search(make_query("How much is the paper bill fee?", embedder), TIER1, 1)[0]
    off = index.search(make_query("hold on my dog is barking", embedder), TIER1, 1)[0]
    assert on.article.slug == "paper-bill-fee"
    assert on.confidence >= 0.5 > off.confidence
    assert 0 <= off.confidence <= 1


def test_modes_and_rrf(articles, embedder):
    q = make_query("NW-500 factory reset", embedder)
    for mode in ("lexical", "vector", "hybrid"):
        hits = MemoryIndex(articles, embedder, mode).search(q, TIER1, 3)
        assert hits[0].article.slug == "nw-500-factory-reset"
    with pytest.raises(ValueError):
        MemoryIndex(articles, embedder, "magic")
    fused = rrf(["a", "b"], ["b", "c"], 1.0)
    assert max(fused, key=fused.get) == "b"
    assert rrf(["a"], ["b"], 0.0)["b"] == 0.0


def test_embedder_is_normalized_and_deterministic():
    e = HashingEmbedder()
    v1, v2 = e.embed(["restart the router", "restart the router"])
    assert abs(float(v1 @ v1) - 1) < 1e-5 and (v1 == v2).all()
    assert float(e.embed([""])[0] @ e.embed([""])[0]) == 0.0
