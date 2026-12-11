import json
from pathlib import Path

from piiguard.cli import main
from piiguard.evals import evaluate, load, load_challenge

ROOT = Path(__file__).resolve().parent.parent


def test_scoring_rules():
    rows = [
        {
            "id": "x",
            "text": "pin 4321 and zip 60614",
            "entities": [
                {"type": "PIN", "start": 4, "end": 8, "sensitive": True},
                {"type": "ZIP", "start": 17, "end": 22, "sensitive": False},
            ],
        }
    ]
    perfect = evaluate(lambda t: [("PIN", 4, 8)], rows)
    assert perfect["recall"] == 1 and perfect["precision"] == 1
    sloppy = evaluate(lambda t: [("NUMBER", 4, 8), ("ZIP", 17, 22), ("X", 0, 3)], rows)
    assert sloppy["recall"] == 1 and sloppy["by_type"]["PIN"]["type_accuracy"] == 0
    assert sloppy["hard_negatives_redacted"] == 1 and sloppy["false_positives"] == 2
    missed = evaluate(lambda t: [("PIN", 4, 6)], rows)  # half the digits left readable
    assert missed["recall"] == 0 and missed["leaked_char_rate"] == 0.5


def test_challenge_markup_and_corpus_files():
    rows = load_challenge()
    assert rows and all(row["text"] for row in rows)
    first = next(r for r in rows if r["entities"])
    e = first["entities"][0]
    assert "[[" not in first["text"] and first["text"][e["start"] : e["end"]]
    assert len(load("test")) == len(load("dev")) == 1200


def test_cli_redact_transcript_and_bench(tmp_path, capsys, monkeypatch):
    assert main(["redact", "my pin is 4321"]) == 0
    assert capsys.readouterr().out.strip() == "my pin is [PIN]"
    assert main(["redact", "pin 4321", "--json"]) == 0
    assert '"type": "PIN"' in capsys.readouterr().out
    samples = ROOT / "data" / "samples"
    assert (
        main(
            [
                "transcript",
                str(samples / "sample_call.json"),
                "--audio",
                str(samples / "sample_call.wav"),
                "--channel",
                "1",
                "--out-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert (tmp_path / "sample_call.redacted.wav").read_bytes()[:4] == b"RIFF"
    assert json.loads((tmp_path / "sample_call.redacted.json").read_text())["ranges"]
    monkeypatch.setattr("piiguard.report.throughput", lambda s=2.0: {"utterances_per_second": 1})
    assert main(["bench"]) == 0


def test_cli_eval_gates_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "piiguard.report.throughput",
        lambda s=2.0: {
            "utterances_per_second": 1,
            "chars_per_second": 1,
            "mean_utterance_chars": 1.0,
        },
    )
    out = tmp_path / "r.md"
    assert main(["eval", "--gate", "--no-presidio", "--no-ner", "--out", str(out)]) == 0
    text = out.read_text()
    assert "## Gates: PASS" in text and "written digits only" in text


def test_corpus_generator_is_reproducible(tmp_path, monkeypatch):
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "gen_corpus", ROOT / "scripts" / "generate_corpus.py"
    )
    gen = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "gen_corpus", gen)
    spec.loader.exec_module(gen)
    monkeypatch.setattr(gen, "ROOT", tmp_path)
    gen.main()
    for split in ("dev", "test"):
        assert (tmp_path / "evals/corpus" / f"{split}.jsonl").read_text() == (
            ROOT / "evals/corpus" / f"{split}.jsonl"
        ).read_text()
