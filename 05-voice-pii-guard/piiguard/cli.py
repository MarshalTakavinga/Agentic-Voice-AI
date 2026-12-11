"""Command line.

piiguard redact "my card is four one one one ..."        # text (or - for stdin)
piiguard transcript call.json [--audio call.wav --channel 1 --out-dir redacted/]
piiguard eval [--gate] [--no-presidio] [--no-ner]
piiguard bench
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from piiguard.guard import Guard
from piiguard.policy import BUILTIN


def _cmd_redact(args) -> int:
    text = sys.stdin.read() if args.text == "-" else args.text
    result = Guard(policy=BUILTIN[args.policy]).redact(text)
    if args.json:
        print(result.model_dump_json(indent=1))
    else:
        print(result.text)
    return 0


def _cmd_transcript(args) -> int:
    from piiguard.audio import redact_audio
    from piiguard.transcripts import redact_transcript

    data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    result = redact_transcript(data, Guard(policy=BUILTIN[args.policy]), pad=args.pad)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(args.transcript).stem
    (out / f"{stem}.redacted.json").write_text(result.model_dump_json(indent=1), encoding="utf-8")
    print(result.text)
    print(
        f"\n{len(result.ranges)} audio ranges, {sum(r.end - r.start for r in result.ranges):.1f}s"
    )
    if args.audio:
        wav = redact_audio(
            Path(args.audio).read_bytes(), result.ranges, mode=args.mode, channel=args.channel
        )
        target = out / f"{Path(args.audio).stem}.redacted.wav"
        target.write_bytes(wav)
        print(f"wrote {target}")
    return 0


def _cmd_eval(args) -> int:
    from piiguard import report

    r = report.run(include_presidio=not args.no_presidio, include_ner=not args.no_ner)
    path = report.write(r, Path(args.out) if args.out else None)
    m = r["results"]["piiguard"]
    for s in ("test", "challenge2"):
        print(
            f"{s}: recall {m[s]['recall']} precision {m[s]['precision']} "
            f"false positives {m[s]['false_positives']}"
        )
    failed = [g for g in r["gates"] if not g["pass"]]
    for g in failed:
        print(f"GATE FAILED: {g['set']} {g['metric']} = {g['value']} (needs {g['rule']})")
    print(f"report: {path}")
    return 1 if (args.gate and failed) else 0


def _cmd_bench(_args) -> int:
    from piiguard.report import throughput

    print(json.dumps(throughput(3.0)))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="piiguard")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("redact", help="redact text")
    r.add_argument("text", help="text, or - to read stdin")
    r.add_argument("--policy", choices=sorted(BUILTIN), default="pci")
    r.add_argument("--json", action="store_true", help="print entities as well")
    r.set_defaults(func=_cmd_redact)
    t = sub.add_parser("transcript", help="redact a word-timed transcript (and its audio)")
    t.add_argument("transcript")
    t.add_argument("--audio", help="16-bit PCM WAV of the same call")
    t.add_argument("--channel", type=int, help="only edit this audio channel")
    t.add_argument("--mode", choices=["beep", "silence"], default="beep")
    t.add_argument("--pad", type=float, default=0.1, help="seconds added around each range")
    t.add_argument("--policy", choices=sorted(BUILTIN), default="pci")
    t.add_argument("--out-dir", default="redacted")
    t.set_defaults(func=_cmd_transcript)
    e = sub.add_parser("eval", help="run the evaluation suite and write the report")
    e.add_argument("--gate", action="store_true")
    e.add_argument("--no-presidio", action="store_true")
    e.add_argument("--no-ner", action="store_true")
    e.add_argument("--out")
    e.set_defaults(func=_cmd_eval)
    b = sub.add_parser("bench", help="throughput benchmark")
    b.set_defaults(func=_cmd_bench)
    args = p.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
