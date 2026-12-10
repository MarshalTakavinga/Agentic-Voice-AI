import httpx
import pytest

from copilot.config import Settings
from copilot.llm import LLM, AnthropicClient, Budget
from copilot.service import Copilot
from copilot.summary import validate_llm


class FakeModel:
    model = "claude-haiku-5-5"

    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = []

    def tool_call(self, *, system, user, tool, max_tokens):
        self.calls.append({"system": system, "user": user, "tool": tool["name"]})
        out = self.outputs.pop(0) if self.outputs else {"reply": "fine", "citations": []}
        if isinstance(out, Exception):
            raise out
        return {"input": out, "usage": {"input_tokens": 1000, "output_tokens": 100}}


def cp_with(index, embedder, model, budget=1.0):
    llm = LLM(model, Budget(budget, model.model))
    return Copilot(Settings(env="test"), index=index, embedder=embedder, llm=llm), llm


def first_reply(cp, agents, text="How much is the paper bill fee?"):
    a = agents["tier1"]
    s = cp.open(a, "CUST-1")
    new = cp.add_segment(s.id, a, "customer", text)
    return s, next(x for x in new if x.kind == "reply")


def paper_id(index):
    return next(a.id for a in index.articles if a.slug == "paper-bill-fee")


def test_grounded_llm_reply_is_used(index, embedder, agents):
    model = FakeModel(
        {
            "reply": "Mailed paper bills cost $2 a month; paperless removes it.",
            "citations": [paper_id(index)],
        }
    )
    cp, llm = cp_with(index, embedder, model)
    s, reply = first_reply(cp, agents)
    assert reply.source == "llm" and reply.citations[0].article_id == paper_id(index)
    assert "[NUM" not in model.calls[0]["user"]
    assert llm.budget.spent > 0


@pytest.mark.parametrize(
    "out",
    [
        {"reply": "Paper bills cost $7 a month.", "citations": ["PAPER"]},  # number not in source
        {"reply": "I've waived the paper bill fee for you.", "citations": ["PAPER"]},  # false claim
        {"reply": "Paper bills cost $2.", "citations": ["KB-9999"]},  # citation not offered
        {"reply": "Your account [NUM ••0002] pays $2.", "citations": ["PAPER"]},  # placeholder
        {"reply": "", "citations": ["PAPER"]},
        {"reply": 5, "citations": "x"},  # malformed
        RuntimeError("timeout"),
    ],
)
def test_rejected_llm_output_falls_back_to_extractive(index, embedder, agents, out):
    if isinstance(out, dict) and out.get("citations") == ["PAPER"]:
        out = {**out, "citations": [paper_id(index)]}
    cp, _ = cp_with(index, embedder, FakeModel(out))
    _, reply = first_reply(cp, agents)
    assert reply.source == "extractive"
    art = cp.index.get(reply.citations[0].article_id, frozenset({"tier1"}))
    assert reply.text in art.body or all(q in art.body for q in reply.citations[0].quotes)


def test_budget_exhausted_means_no_call(index, embedder, agents):
    model = FakeModel()
    cp, llm = cp_with(index, embedder, model, budget=0.0)
    _, reply = first_reply(cp, agents)
    assert reply.source == "extractive" and model.calls == [] and llm.last_error == "budget"


def test_budget_accounting():
    b = Budget(0.001, "claude-haiku-5-5")
    assert b.charge({"input_tokens": 1_000_000, "output_tokens": 0}) == pytest.approx(0.10)
    assert not b.available()
    b._day = "2000-01-01"
    assert b.available()
    assert Budget(1, "unknown-model").price["input"] == 1.0


def test_llm_summary_notes_accepted_and_rejected(index, embedder, agents):
    good = {"notes": "Customer asked about the paper bill fee. Explained paperless billing."}
    cp, _ = cp_with(index, embedder, FakeModel({"reply": "x", "citations": []}, good))
    s, _ = first_reply(cp, agents)
    summary = cp.end(s.id, agents["tier1"])
    assert summary.notes_source == "llm" and summary.notes == good["notes"]

    bad = {"notes": "I credited the customer $50 and scheduled a technician."}
    cp, _ = cp_with(index, embedder, FakeModel({"reply": "x", "citations": []}, bad))
    s, _ = first_reply(cp, agents)
    assert cp.end(s.id, agents["tier1"]).notes_source == "template"


def test_summary_validation_rules():
    assert validate_llm("", "t", []) == "length"
    assert validate_llm("acct [NUM ••1234]", "t", []) == "placeholder"
    assert validate_llm("Paid 99 dollars.", "paid 45", []) == "ungrounded_number"
    assert validate_llm("We applied a credit.", "my bill", []) == "unapproved_action"
    assert validate_llm("Customer asked about a credit.", "can I get a credit", []) is None


def test_anthropic_client_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "content": [{"type": "tool_use", "name": "t", "input": {"reply": "hi"}}],
                "usage": {"input_tokens": 3, "output_tokens": 1},
            },
        )

    c = AnthropicClient(
        "sk-test", "claude-haiku-5-5", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    out = c.tool_call(system="s", user="u", tool={"name": "t", "input_schema": {}}, max_tokens=10)
    assert out["input"] == {"reply": "hi"}
    assert seen["headers"]["x-api-key"] == "sk-test"
    assert b'"tool_choice":{"type":"tool","name":"t"}' in seen["body"].replace(b" ", b"")


def test_llm_enabled_from_settings(index, embedder):
    from pydantic import SecretStr

    cp = Copilot(
        Settings(env="test", llm_enabled=True, anthropic_api_key=SecretStr("k")),
        index=index,
        embedder=embedder,
    )
    assert cp.llm is not None and cp.llm.client.model == "claude-haiku-5-5"
    assert (
        Copilot(Settings(env="test", llm_enabled=True), index=index, embedder=embedder).llm is None
    )
