"""Run the evaluation suite, apply the gates and write evals/latest_report.md.

Sets scored:
* test: generated, held-out templates (the headline)     * dev: generated, used for tuning
* challenge: hand-written messy speech; the first run before any fix is kept in
  evals/challenge/first_run.txt, and evals/challenge/challenge2.txt is a second set written after
  all rules were final and never used for changes.

Configurations: the full engine; written digits only (what plain regex tools see); the full engine
plus spaCy names; and Microsoft Presidio's defaults when it is installed.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

from piiguard.evals import ROOT, evaluate, guard_redactor, load, load_challenge
from piiguard.guard import Guard

GATES = {
    # (set, metric or type) -> (rule, target)
    ("test", "recall"): (">=", 0.98),
    ("test", "precision"): (">=", 0.97),
    ("test", "CREDIT_CARD"): (">=", 0.995),
    ("test", "US_SSN"): (">=", 0.99),
    ("test", "hard_negatives_redacted"): ("<=", 2),
    ("challenge", "CREDIT_CARD"): ("==", 1.0),
    ("challenge2", "CREDIT_CARD"): ("==", 1.0),
    ("challenge2", "recall"): (">=", 0.85),
}

SETS = {
    "test": lambda: load("test"),
    "dev": lambda: load("dev"),
    "challenge": lambda: load_challenge(),
    "challenge2": lambda: load_challenge(ROOT / "evals" / "challenge" / "challenge2.txt"),
}


def configs(include_presidio: bool, include_ner: bool) -> dict:
    out = {
        "piiguard": guard_redactor(Guard()),
        "written digits only": guard_redactor(Guard(spoken=False)),
    }
    if include_ner:
        from piiguard.ner import load as load_ner

        ner = load_ner()
        if ner is not None:
            out["piiguard + spaCy names"] = guard_redactor(Guard(ner=ner))
    if include_presidio:
        try:
            from piiguard.baseline import presidio_redactor

            out["Presidio (defaults)"] = presidio_redactor()
        except (ImportError, OSError):
            pass
    return out


def throughput(seconds: float = 2.0) -> dict:
    rows = load("test")
    guard = Guard()
    texts = [r["text"] for r in rows]
    n, chars, t0 = 0, 0, time.perf_counter()
    while time.perf_counter() - t0 < seconds:
        for t in texts:
            guard.redact(t)
            chars += len(t)
        n += len(texts)
    elapsed = time.perf_counter() - t0
    return {
        "utterances_per_second": round(n / elapsed),
        "chars_per_second": round(chars / elapsed),
        "mean_utterance_chars": round(chars / n, 1),
    }


def run(include_presidio: bool = True, include_ner: bool = True) -> dict:
    data = {name: loader() for name, loader in SETS.items()}
    results: dict[str, dict] = {}
    for cname, redactor in configs(include_presidio, include_ner).items():
        results[cname] = {s: evaluate(redactor, rows) for s, rows in data.items()}
    main = results["piiguard"]
    gates = []
    for (s, metric), (op, target) in GATES.items():
        r = main[s]
        value = r[metric] if metric in r else r["by_type"].get(metric, {}).get("recall")
        ok = (
            value is not None
            and {"==": value == target, ">=": value >= target, "<=": value <= target}[op]
        )
        gates.append(
            {"set": s, "metric": metric, "rule": f"{op} {target}", "value": value, "pass": ok}
        )
    first_run = (ROOT / "evals" / "challenge" / "first_run.txt").read_text(encoding="utf-8")
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "sizes": {
            s: {
                "utterances": len(rows),
                "sensitive": sum(e["sensitive"] for r in rows for e in r["entities"]),
            }
            for s, rows in data.items()
        },
        "results": results,
        "throughput": throughput(),
        "challenge_first_run": json.loads(first_run.splitlines()[1].replace("'", '"')),
        "gates": gates,
        "passed": all(g["pass"] for g in gates),
    }


def _p(v) -> str:
    return "–" if v is None else f"{v * 100:.1f}%"


def markdown(r: dict) -> str:
    main = r["results"]["piiguard"]
    lines = [
        "# Voice PII Guard: eval report",
        "",
        f"Generated {r['generated']}. All data synthetic. Policy `pci`. Scoring: a sensitive "
        "span counts as caught when at least 90% of its characters are replaced; redacting a "
        "hard negative or unlabeled text is a false positive.",
        "",
        f"## Gates: {'PASS' if r['passed'] else 'FAIL'}",
        "",
        "| Set | Metric | Rule | Value | |",
        "|---|---|---|---|---|",
    ]
    for g in r["gates"]:
        v = g["value"]
        shown = _p(v) if isinstance(v, float) and v <= 1 else v
        lines.append(
            f"| {g['set']} | {g['metric']} | {g['rule']} | {shown} | "
            f"{'✅' if g['pass'] else '❌ fail'} |"
        )
    lines += [
        "",
        "## Comparison",
        "",
        "| Configuration | Set | Recall | Precision | False positives | Leaked chars | "
        "Utterances/s |",
        "|---|---|---|---|---|---|---|",
    ]
    for cname, sets in r["results"].items():
        for s in ("test", "challenge2", "challenge"):
            m = sets[s]
            lines.append(
                f"| {cname} | {s} | {_p(m['recall'])} | {_p(m['precision'])} | "
                f"{m['false_positives']} | {_p(m['leaked_char_rate'])} | "
                f"{m['utterances_per_second']:,.0f} |"
            )
    sizes = r["sizes"]
    lines += [
        "",
        f"Sets: test {sizes['test']['utterances']} utterances ({sizes['test']['sensitive']} "
        f"sensitive spans), dev {sizes['dev']['utterances']} ({sizes['dev']['sensitive']}), "
        f"challenge {sizes['challenge']['utterances']} ({sizes['challenge']['sensitive']}), "
        f"challenge2 {sizes['challenge2']['utterances']} ({sizes['challenge2']['sensitive']}).",
        "",
        "## Per entity type (piiguard)",
        "",
        "| Type | Test n | Test recall | Test precision | Type correct | Challenge2 n | "
        "Challenge2 recall |",
        "|---|---|---|---|---|---|---|",
    ]
    types = sorted(set(main["test"]["by_type"]) | set(main["challenge2"]["by_type"]))
    for t in types:
        a = main["test"]["by_type"].get(t, {})
        b = main["challenge2"]["by_type"].get(t, {})
        if not a.get("n") and not b.get("n"):
            continue
        lines.append(
            f"| {t} | {a.get('n', 0)} | {_p(a.get('recall'))} | "
            f"{_p(a.get('precision'))} | {_p(a.get('type_accuracy'))} | "
            f"{b.get('n', 0)} | {_p(b.get('recall'))} |"
        )
    fr = r["challenge_first_run"]
    tp = r["throughput"]
    lines += [
        "",
        "## Challenge set history",
        "",
        f"`challenge.txt` first run, before any fix: recall {_p(fr['recall'])} on "
        f"{fr['sensitive_spans']} sensitive spans, one wrong redaction (a private router IP); "
        f"precision {_p(fr['precision'])} as recorded in "
        "[`first_run.txt`](challenge/first_run.txt), 97.7% under the corrected scoring (the "
        "original scorer counted a redacted hard negative twice). Its misses were fixed, so its "
        "current score is no longer a held-out number. `challenge2.txt` was written after the "
        "rules were final and has not been used for any change.",
        "",
        f"## Throughput\n\n{tp['utterances_per_second']:,} utterances/s "
        f"({tp['chars_per_second']:,} chars/s, mean {tp['mean_utterance_chars']} chars), "
        "single process, rule engine only.",
    ]
    misses = [m for m in main["challenge2"]["misses"]] + [
        {**m, "span": m.get("span", "")} for m in main["challenge2"]["false_positive_examples"]
    ]
    if misses:
        lines += ["", "## Challenge2 misses and false positives", ""]
        for m in main["challenge2"]["misses"]:
            lines.append(f'- missed {m["type"]}: "{m["text"]}"')
        for m in main["challenge2"]["false_positive_examples"]:
            lines.append(f'- false positive {m["type"]}: "{m["text"]}"')
    return "\n".join(lines) + "\n"


def write(r: dict, path: Path | None = None) -> Path:
    path = path or ROOT / "evals" / "latest_report.md"
    path.write_text(markdown(r), encoding="utf-8", newline="\n")
    return path
