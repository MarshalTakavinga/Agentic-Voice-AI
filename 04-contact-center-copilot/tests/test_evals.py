import json
from pathlib import Path

from copilot.cli import main
from copilot.evals.retrieval import evaluate, load_questions
from copilot.evals.run import ROOT, markdown, run_all


class LeakyIndex:
    """An index that ignores permissions: the eval must catch it."""

    name = "leaky"

    def __init__(self, inner):
        self.inner = inner

    def search(self, query, groups, k):
        return self.inner.search(
            query, frozenset({"tier1", "billing", "tech", "retention", "supervisor"}), k
        )


def test_retrieval_eval_catches_leaks(index, embedder):
    qs = [q for q in load_questions(ROOT / "evals" / "questions.jsonl") if q.groups != ["tier1"]][
        :6
    ]
    assert evaluate(index, embedder, qs)["leaks"] == []
    assert evaluate(LeakyIndex(index), embedder, qs)["leaks"]


def test_full_eval_passes_gates(settings):
    r = run_all(settings)
    assert r["passed"], [g for g in r["gates"] if not g["pass"]]
    md = markdown(r)
    assert "## Gates: PASS" in md and "Scripted calls (held out)" in md
    assert r["calls"]["citation_validity"] == 1.0 and r["calls"]["permission_violations"] == 0


def test_cli_commands(tmp_path, capsys):
    out = tmp_path / "report.md"
    assert main(["eval", "--out", str(out), "--json", str(tmp_path / "r.json"), "--gate"]) == 0
    assert out.read_text().startswith("# Contact Center Copilot")
    assert json.loads((tmp_path / "r.json").read_text())["passed"]
    assert main(["search", "red LOS light NW-500", "-k", "2"]) == 0
    assert "NW-500" in capsys.readouterr().out
    schema = tmp_path / "s.json"
    assert main(["schema", "--out", str(schema)]) == 0
    assert json.loads(schema.read_text())["title"] == "Summary"
    call = ROOT / "evals" / "calls" / "02_late_fee_billing.yaml"
    assert main(["simulate", "--call", str(call)]) == 0
    assert '"disposition": "resolved"' in capsys.readouterr().out


def test_committed_schema_is_current():
    from copilot.summary import Summary

    committed = json.loads(Path(ROOT / "docs" / "summary.schema.json").read_text())
    assert committed == Summary.model_json_schema(), "run: copilot schema"


def test_committed_kb_matches_generator(tmp_path, monkeypatch):
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("gen_kb", ROOT / "scripts" / "generate_kb.py")
    gen = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "gen_kb", gen)  # dataclasses look their module up
    spec.loader.exec_module(gen)
    (tmp_path / "data").mkdir()
    (tmp_path / "evals").mkdir()
    monkeypatch.setattr(gen, "ROOT", tmp_path)
    gen.main()
    for rel in ("data/kb/articles.jsonl", "evals/questions.jsonl"):
        assert (tmp_path / rel).read_text() == (ROOT / rel).read_text(), f"regenerate {rel}"
