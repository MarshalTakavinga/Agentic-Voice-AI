"""Command line: evals, a terminal call simulator, KB search, and schema export.

copilot eval [--store pgvector --pg-dsn DSN] [--out evals/latest_report.md] [--gate]
copilot simulate [--agent a.rivera] [--call evals/calls/01_fiber_los_red.yaml]
copilot search "red light on my NW-500" [--agent a.rivera]
copilot schema [--out docs/summary.schema.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from copilot.config import Settings
from copilot.observability import configure_logging

ROOT = Path(__file__).resolve().parent.parent


def _settings(**overrides) -> Settings:
    return Settings(env="local", log_level="WARNING", **overrides)


def _cmd_eval(args) -> int:
    from copilot.evals.run import markdown, run_all

    settings = _settings()
    index = None
    if args.store == "pgvector":
        from copilot.embeddings import HashingEmbedder
        from copilot.kb import load_articles
        from copilot.retrieval.pgvector import PgVectorIndex

        index = PgVectorIndex(args.pg_dsn, HashingEmbedder())
        index.load(load_articles(settings.data_dir))
    result = run_all(settings, index)
    report = markdown(result)
    out = Path(
        args.out
        or ROOT / "evals" / ("latest_report.md" if args.store == "memory" else "pgvector_report.md")
    )
    out.write_text(report, encoding="utf-8", newline="\n")
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=1), encoding="utf-8")
    h = result["headline_test"]["by_kind"]
    c = result["calls"]
    print(
        f"store={result['store']} lexical r@5={h['lexical']['recall@5']} paraphrase "
        f"r@5={h['paraphrase']['recall@5']} leaks={len(result['full']['leaks'])} | calls: "
        f"correct={c['reply_correct']} wrong={c['reply_wrong']} citations valid="
        f"{c['citation_validity']} summary fields={c['summary_field_accuracy']}"
    )
    failed = [g for g in result["gates"] if not g["pass"]]
    for g in failed:
        print(f"GATE FAILED: {g['gate']} = {g['value']} (needs {g['rule']})")
    print(f"report: {out}")
    return 1 if (args.gate and failed) else 0


def _print_suggestions(new) -> None:
    for s in new:
        tag = s.action or s.kind
        conf = f" ({s.confidence:.2f})" if s.confidence is not None else ""
        print(f"   [{tag}]{conf} {s.text}")
        for c in s.citations:
            print(f"        ↳ {c.article_id} {c.title}")


def _cmd_simulate(args) -> int:
    from copilot.agents import load_directory
    from copilot.service import Copilot

    settings = _settings()
    configure_logging(settings.log_level)
    copilot = Copilot(settings)
    directory = load_directory(settings)
    call = yaml.safe_load(Path(args.call).read_text(encoding="utf-8")) if args.call else None
    agent = directory.agents[call["agent"] if call else args.agent]
    session = copilot.open(agent, call.get("customer_ref") if call else args.customer_ref)
    print(f"Copilot session for {agent.name} ({', '.join(sorted(agent.groups))}).")
    if call:
        for step in call["steps"]:
            if "approve" in step:
                offer = next(
                    (
                        s
                        for s in session.suggestions
                        if s.action == step["approve"] and s.status == "open"
                    ),
                    None,
                )
                done = (
                    copilot.decide(
                        session.id, agent, offer.id, approve=True, amount=step.get("amount")
                    )
                    if offer
                    else copilot.act(session.id, agent, step["approve"], step.get("amount"))
                )
                print(f"** agent approved {done.action}: {done.result['reference']}")
                continue
            speaker = "customer" if "customer" in step else "agent"
            print(f"{speaker}: {step[speaker]}")
            _print_suggestions(copilot.add_segment(session.id, agent, speaker, step[speaker]))
    else:
        print("Type customer lines. Prefix agent lines with 'a:'. Empty line ends the call.")
        for line in sys.stdin:
            line = line.strip()
            if not line:
                break
            speaker, text = ("agent", line[2:]) if line.startswith("a:") else ("customer", line)
            _print_suggestions(copilot.add_segment(session.id, agent, speaker, text))
    print(json.dumps(copilot.end(session.id, agent).model_dump(mode="json"), indent=1))
    return 0


def _cmd_search(args) -> int:
    from copilot.agents import load_directory
    from copilot.retrieval import build_index, make_query

    settings = _settings()
    agent = load_directory(settings).agents[args.agent]
    index = build_index(settings)
    for h in index.search(make_query(args.query, index.embedder), agent.groups, args.k):
        print(f"{h.confidence:.2f}  {h.article.id}  {h.article.title}  [{h.article.category}]")
    return 0


def _cmd_schema(args) -> int:
    from copilot.summary import Summary

    out = Path(args.out or ROOT / "docs" / "summary.schema.json")
    out.write_text(
        json.dumps(Summary.model_json_schema(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="copilot")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eval", help="run evals and write the report")
    e.add_argument("--store", choices=["memory", "pgvector"], default="memory")
    e.add_argument("--pg-dsn", default="postgresql://postgres@localhost:5432/copilot")
    e.add_argument("--out")
    e.add_argument("--json")
    e.add_argument("--gate", action="store_true", help="exit 1 if a gate fails")
    e.set_defaults(func=_cmd_eval)
    s = sub.add_parser("simulate", help="run a call in the terminal")
    s.add_argument("--agent", default="a.rivera")
    s.add_argument("--customer-ref", default="CUST-10000002")
    s.add_argument("--call", help="replay a scripted call YAML")
    s.set_defaults(func=_cmd_simulate)
    q = sub.add_parser("search", help="search the KB as an agent")
    q.add_argument("query")
    q.add_argument("--agent", default="a.rivera")
    q.add_argument("-k", type=int, default=5)
    q.set_defaults(func=_cmd_search)
    sc = sub.add_parser("schema", help="export the summary JSON Schema")
    sc.add_argument("--out")
    sc.set_defaults(func=_cmd_schema)
    args = p.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
