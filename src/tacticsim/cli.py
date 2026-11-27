"""Command line interface for TACTIC SIM."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from tacticsim import __version__
from tacticsim.importer import ScenarioValidationError, import_scenario
from tacticsim.models import Scenario
from tacticsim.pipeline import analyze
from tacticsim.report import render_html, render_markdown

SAMPLE_PATH = Path(__file__).resolve().parent / "data" / "sample.json"


def _load_sample_text() -> str:
    return SAMPLE_PATH.read_text(encoding="utf-8")


def cmd_sample(_: argparse.Namespace) -> int:
    print(_load_sample_text())
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        scenario: Scenario = import_scenario(args.file)
    except ScenarioValidationError as exc:
        for error in exc.errors:
            print(f"ERROR {error}", file=sys.stderr)
        return 1
    print(
        f"OK: {scenario.name}: {len(scenario.assets)} assets, {len(scenario.techniques)} techniques, "
        f"{len(scenario.controls)} controls, {len(scenario.links)} links"
    )
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    try:
        result = analyze(args.file, runs=args.runs, seed=args.seed, disable=args.disable or ())
    except ScenarioValidationError as exc:
        for error in exc.errors:
            print(f"ERROR {error}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1

    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.md:
        Path(args.md).write_text(render_markdown(result), encoding="utf-8")
    if args.o:
        Path(args.o).write_text(render_html(result), encoding="utf-8")

    summary = result["summary"]
    print(
        f"{result['name']}: score {summary['score']:.2f}/10 ({summary['rating']}), "
        f"breach probability {summary['breach_probability']:.4f}, "
        f"paths {summary['paths']}, runs {summary['runs']}, seed {summary['seed']}"
    )
    if args.fail_on is not None and summary["score"] >= args.fail_on:
        print(f"FAIL: score {summary['score']:.2f} >= threshold {args.fail_on:.2f}", file=sys.stderr)
        return 1
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        print("ERROR: install the server extra: pip install -e '.[server]'", file=sys.stderr)
        return 1
    from tacticsim.api import create_app

    uvicorn.run(create_app(args.db), host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tacticsim", description="Offline TACTIC SIM scenario simulator")
    parser.add_argument("--version", action="version", version=f"tacticsim {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("sample", help="print the packaged sample scenario as JSON").set_defaults(func=cmd_sample)

    validate = subparsers.add_parser("validate", help="validate a scenario file without simulating")
    validate.add_argument("file")
    validate.set_defaults(func=cmd_validate)

    analyze_parser = subparsers.add_parser("analyze", help="validate and simulate a scenario")
    analyze_parser.add_argument("file")
    analyze_parser.add_argument("-o", dest="o", metavar="REPORT.html", help="write a self-contained HTML report")
    analyze_parser.add_argument("--md", metavar="REPORT.md", help="write a Markdown report")
    analyze_parser.add_argument("--json", dest="json", metavar="OUT.json", help="write the JSON result")
    analyze_parser.add_argument("--runs", type=int, help="override the scenario run count (1..10000)")
    analyze_parser.add_argument("--seed", type=int, help="override the scenario seed")
    analyze_parser.add_argument("--disable", help="comma-separated control ids to disable")
    analyze_parser.add_argument("--fail-on", type=float, help="exit 1 when score >= threshold")
    analyze_parser.set_defaults(func=cmd_analyze)

    serve = subparsers.add_parser("serve", help="serve the Web UI and API on localhost")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--db", help="SQLite history path (default: TACTICSIM_DB or ~/.tacticsim/history.db)")
    serve.set_defaults(func=cmd_serve)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))
