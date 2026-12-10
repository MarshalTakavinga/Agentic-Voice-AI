from copilot.text import expand, stem, tokens


def test_stem_joins_inflections():
    assert stem("outages") == stem("outage")
    assert stem("restarting") == stem("restart")
    assert stem("cancellation") == stem("cancel")
    assert stem("moving") == stem("move")
    assert stem("fee") == "fee"
    assert stem("500") == "500"


def test_product_codes_stay_whole_and_split():
    toks = tokens("My NW-500 is blinking")
    assert "nw-500" in toks and "500" in toks
    assert "my" not in toks and "is" not in toks


def test_contractions_leave_no_fragments():
    assert tokens("I can't hear, it's off") == ["hear"]


def test_expansion_adds_article_vocabulary_once():
    extra = expand(tokens("the box keeps dropping wifi"))
    assert "gateway" in extra
    assert len(extra) == len(set(extra))
    assert expand(tokens("gateway")) == []
