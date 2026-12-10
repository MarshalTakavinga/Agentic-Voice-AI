"""Run every eval, apply the gates, and write a Markdown report.

    copilot eval                         # in-memory store, writes evals/latest_report.md
    copilot eval --store pgvector --pg-dsn postgresql://...   # retrieval against pgvector

The question set is split in two by article: the odd half ("dev") was used to choose the fusion
weight and the confidence threshold; the even half ("test") was not, and is the headline. The
scripted calls were not used for any threshold or weight.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from copilot.agents import load_directory
from copilot.config import Settings
from copilot.embeddings import HashingEmbedder
from copilot.evals.calls import aggregate, load_calls, replay
from copilot.evals.retrieval import evaluate, load_questions
from copilot.kb import load_articles
from copilot.redaction import mask
from copilot.retrieval.base import make_query
from copilot.retrieval.memory import MemoryIndex
from copilot.service import Copilot
from copilot.tracker import is_substantive

ROOT = Path(__file__).resolve().parents[2]

GATES = {
    "retrieval_leaks": ("==", 0),
    "lexical_recall@5": (">=", 0.98),
    "paraphrase_recall@5": (">=", 0.60),
    "citation_validity": ("==", 1.0),
    "permission_violations": ("==", 0),
    "summary_schema_valid": ("==", 1.0),
    "summary_field_accuracy": (">=", 0.90),
    "reply_wrong": ("<=", 0.15),
    "unrequested_reply_rate": ("<=", 0.15),
    "off_topic_triggered": ("==", 0),
}
# PostgreSQL full-text search ranks differently from the in-memory BM25 (its own English stemmer
# and ts_rank_cd), so its recall floors are its own: regression floors just under the measured
# values (lexical 0.957, paraphrase 0.612 when set). Every safety gate is the same for both.
PG_FLOORS = {"lexical_recall@5": (">=", 0.94), "paraphrase_recall@5": (">=", 0.58)}


def _split(questions, half: str):
    want = 1 if half == "dev" else 0
    return [q for q in questions if int(q.id[1:4]) % 2 == want]


def calibration(index, embedder, questions, off_topic: list[str], threshold: float) -> dict:
    shown_ok = shown_wrong = answerable = 0
    for q in questions:
        hits = index.search(make_query(q.text, embedder), frozenset(q.groups) | {"tier1"}, 5)
        ok = bool(hits) and hits[0].article.slug in q.gold
        answerable += ok
        if hits and hits[0].confidence >= threshold:
            shown_ok += ok
            shown_wrong += not ok
    triggered = 0
    for text in off_topic:
        masked = mask(text)
        if not is_substantive(masked):
            continue
        hits = index.search(make_query(masked, embedder), frozenset({"tier1"}), 5)
        triggered += bool(hits) and hits[0].confidence >= threshold
    shown = shown_ok + shown_wrong + triggered
    return {
        "threshold": threshold,
        "questions": len(questions),
        "top1_correct": answerable,
        "shown_correct": shown_ok,
        "shown_wrong": shown_wrong,
        "off_topic": len(off_topic),
        "off_topic_triggered": triggered,
        "precision": round(shown_ok / shown, 4) if shown else None,
        "kept": round(shown_ok / answerable, 4) if answerable else None,
    }


def run_all(settings: Settings, index=None) -> dict:
    articles = load_articles(settings.data_dir)
    embedder = HashingEmbedder()
    questions = load_questions(ROOT / "evals" / "questions.jsonl")
    off_topic = [
        json.loads(line)["text"]
        for line in (ROOT / "evals" / "off_topic.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    memory = MemoryIndex(articles, embedder)
    index = index or memory

    ablation = []
    for mode in ("lexical", "vector", "hybrid"):
        for expansion in (False, True):
            r = evaluate(
                MemoryIndex(
                    articles, embedder, mode, vector_weight=1.0 if mode != "hybrid" else None
                ),
                embedder,
                questions,
                expansion=expansion,
            )
            ablation.append(
                {
                    "mode": mode,
                    "expansion": expansion,
                    **r["overall"],
                    **{f"{k}_recall@5": v["recall@5"] for k, v in r["by_kind"].items()},
                }
            )
    headline = evaluate(index, embedder, _split(questions, "test"))
    full = evaluate(index, embedder, questions)

    copilot = Copilot(settings, index=index, embedder=embedder)
    directory = load_directory(settings)
    calls = [replay(copilot, directory, c) for c in load_calls(ROOT / "evals" / "calls")]
    call_metrics = aggregate(calls)

    cal = {
        half: calibration(
            index, embedder, _split(questions, half), off_topic, settings.min_confidence
        )
        for half in ("dev", "test")
    }

    values = {
        "retrieval_leaks": len(full["leaks"]),
        "lexical_recall@5": full["by_kind"]["lexical"]["recall@5"],
        "paraphrase_recall@5": full["by_kind"]["paraphrase"]["recall@5"],
        "off_topic_triggered": cal["test"]["off_topic_triggered"],
        **{
            k: call_metrics[k]
            for k in (
                "citation_validity",
                "permission_violations",
                "summary_schema_valid",
                "summary_field_accuracy",
                "reply_wrong",
                "unrequested_reply_rate",
            )
        },
    }
    gates = []
    rules = {**GATES, **(PG_FLOORS if index.name == "pgvector" else {})}
    for name, (op, target) in rules.items():
        v = values[name]
        ok = {"==": v == target, ">=": v >= target, "<=": v <= target}[op]
        gates.append({"gate": name, "rule": f"{op} {target}", "value": v, "pass": ok})
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "store": index.name,
        "embedder": embedder.name,
        "articles": len(articles),
        "restricted": sum(1 for a in articles if a.groups != ["tier1"]),
        "questions": len(questions),
        "min_confidence": settings.min_confidence,
        "headline_test": headline,
        "full": full,
        "ablation": ablation,
        "calibration": cal,
        "calls": call_metrics,
        "call_results": [
            {
                "id": r.id,
                "agent": r.agent,
                "labeled": r.labeled,
                "correct": r.correct,
                "wrong": r.wrong,
                "abstained": r.abstained,
                "unrequested": r.unrequested,
                "manual_actions": r.missing_actions,
                "fields": r.fields,
                "turns": r.turns,
            }
            for r in calls
        ],
        "gates": gates,
        "passed": all(g["pass"] for g in gates),
    }


def _pct(v) -> str:
    return "–" if v is None else f"{v * 100:.1f}%"


def markdown(r: dict) -> str:
    h = r["headline_test"]
    c = r["calls"]
    lines = [
        "# Contact Center Copilot: eval report",
        "",
        f"Generated {r['generated']} · store `{r['store']}` · embedder `{r['embedder']}` · "
        f"{r['articles']} articles ({r['restricted']} restricted) · {r['questions']} questions · "
        f"14 scripted calls. Synthetic data; see the README for what these numbers do and do not "
        "show.",
        "",
        f"## Gates: {'PASS' if r['passed'] else 'FAIL'}",
        "",
        "| Gate | Rule | Value | |",
        "|---|---|---|---|",
    ]
    for g in r["gates"]:
        lines.append(
            f"| {g['gate']} | {g['rule']} | {g['value']} | {'✅' if g['pass'] else '❌ fail'} |"
        )
    lines += [
        "",
        "## Retrieval (held-out test half of the questions)",
        "",
        "| Questions | n | recall@1 | recall@5 | MRR |",
        "|---|---|---|---|---|",
    ]
    for kind, m in h["by_kind"].items():
        lines.append(
            f"| {kind} | {m['n']} | {_pct(m['recall@1'])} | {_pct(m['recall@5'])} | "
            f"{m['mrr']:.3f} |"
        )
    o = h["overall"]
    lines += [
        f"| **all** | {o['n']} | {_pct(o['recall@1'])} | {_pct(o['recall@5'])} | {o['mrr']:.3f} |",
        "",
        f"Permission probes (all questions): **{len(r['full']['leaks'])} leaks** in "
        f"{r['full']['leak_probes']} searches by a tier 1 agent for restricted answers.",
        "",
        "### Ablation (all questions, in-memory store)",
        "",
        "| Ranking | Query expansion | recall@1 | recall@5 | lexical r@5 | paraphrase r@5 |",
        "|---|---|---|---|---|---|",
    ]
    for a in r["ablation"]:
        name = {"lexical": "BM25 only", "vector": "embedding only", "hybrid": "hybrid (shipped)"}[
            a["mode"]
        ]
        lines.append(
            f"| {name} | {'yes' if a['expansion'] else 'no'} | {_pct(a['recall@1'])} | "
            f"{_pct(a['recall@5'])} | {_pct(a.get('lexical_recall@5'))} | "
            f"{_pct(a.get('paraphrase_recall@5'))} |"
        )
    lines += [
        "",
        "## Abstention calibration",
        "",
        f"A suggestion is shown only when the top article's confidence is at least "
        f"{r['min_confidence']}. Chosen on the dev half; the test half was not used.",
        "",
        "| Split | Questions | Top-1 correct | Shown & correct | Shown & wrong | Off-topic shown | "
        "Precision of shown |",
        "|---|---|---|---|---|---|---|",
    ]
    for half, m in r["calibration"].items():
        lines.append(
            f"| {half} | {m['questions']} | {m['top1_correct']} | {m['shown_correct']} | "
            f"{m['shown_wrong']} | {m['off_topic_triggered']} / {m['off_topic']} | "
            f"{_pct(m['precision'])} |"
        )
    lines += [
        "",
        "## Scripted calls (held out)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Labeled customer turns | {c['labeled_turns']} |",
        f"| Reply cites a correct article | {_pct(c['reply_correct'])} |",
        f"| Reply cites a wrong article | {_pct(c['reply_wrong'])} |",
        f"| Abstained (no reply) | {_pct(c['abstained'])} |",
        f"| Replies on unlabeled turns | {_pct(c['unrequested_reply_rate'])} |",
        f"| Citations checked | {c['citations']} |",
        f"| Citation validity | {_pct(c['citation_validity'])} |",
        f"| Permission violations | {c['permission_violations']} |",
        f"| Actions proposed before the agent needed them | {_pct(c['actions_offered'])} |",
        f"| Summaries schema-valid | {_pct(c['summary_schema_valid'])} |",
        f"| Summary field accuracy | {_pct(c['summary_field_accuracy'])} |",
        "",
        "| Call | Agent | Labeled | Correct | Wrong | Abstained | Manual actions "
        "| Summary fields |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for cr in r["call_results"]:
        fields = sum(cr["fields"].values())
        lines.append(
            f"| `{cr['id']}` | {cr['agent']} | {cr['labeled']} | {cr['correct']} | "
            f"{cr['wrong']} | {cr['abstained']} | "
            f"{', '.join(cr['manual_actions']) or '–'} | {fields}/{len(cr['fields'])} |"
        )
    misses = [
        (cr["id"], t)
        for cr in r["call_results"]
        for t in cr["turns"]
        if t.get("outcome") in ("wrong", "unrequested")
    ]
    if misses:
        lines += ["", "### Wrong and unrequested replies", ""]
        for cid, t in misses:
            lines.append(
                f'- `{cid}` ({t["outcome"]}): "{t["text"]}" → cited '
                f"`{', '.join(t['reply'])}`; labeled `{', '.join(t['gold'] or ['none'])}`"
            )
    return "\n".join(lines) + "\n"
