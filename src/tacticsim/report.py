"""Markdown and self-contained HTML report rendering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

VIEWER_PATH = Path(__file__).resolve().parent / "web" / "viewer.html"
DATA_MARKER = "/*TACTICSIM_DATA*/null"


def _cell(value: Any) -> str:
    """Escape a value for use in a Markdown table cell."""
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _num(value: Any) -> str:
    return f"{float(value):.2f}"


def render_markdown(result: dict[str, Any]) -> str:
    """Render a human-readable Markdown report."""
    summary = result["summary"]
    lines = [
        f"# TACTIC SIM report: {result.get('name', 'Unnamed scenario')}",
        "",
        f"_Generated: {result.get('generated_at', 'unknown')} (tool {result.get('tool_version', '?')})_",
        "",
        "## Simulation summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Score | {_num(summary['score'])} / 10 ({summary['rating']}) |",
        f"| Runs | {summary['runs']} |",
        f"| Seed | {summary['seed']} |",
        f"| Breach probability | {_num(summary['breach_probability'] * 100)}% |",
        f"| Detected-breach probability | {_num(summary['detected_probability'] * 100)}% |",
        f"| Median breach time | {_num(summary['median_time_min'])} min |",
        f"| Attack paths | {summary['paths']} |",
        "",
        "The score is breach probability on a 0..10 scale. Rankings below are seeded what-if",
        "simulations of removing one control at a time, not guarantees about real systems.",
        "",
        "## Attack paths (top 10)",
        "",
        "| # | Path | Attempts | Breaches | Detected | Success rate | Median min |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    if result["paths"]:
        for index, path in enumerate(result["paths"], 1):
            nodes = " -> ".join(path["nodes"])
            lines.append(
                f"| {index} | {_cell(nodes)} | {path['attempts']} | {path['breaches']} | "
                f"{path['detections']} | {_num(path['success_rate'] * 100)}% | {_num(path['median_time_min'])} |"
            )
    else:
        lines.append("| - | No qualifying path | 0 | 0 | 0 | 0.00% | 0.00 |")

    lines += [
        "",
        "## Techniques and control-adjusted probabilities",
        "",
        "| ID | Technique | Asset | Tactic | p | p effective | d | d effective | Controls |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for technique in result["techniques"]:
        lines.append(
            f"| {_cell(technique['id'])} | {_cell(technique['name'])} | {_cell(technique['asset'])} | "
            f"{_cell(technique['tactic'])} | "
            f"{_num(technique['probability'])} | {_num(technique['effective_probability'])} | "
            f"{_num(technique['detection_probability'])} | {_num(technique['effective_detection_probability'])} | "
            f"{_cell(', '.join(technique['controls']))} |"
        )

    lines += [
        "",
        "## Controls",
        "",
        "| ID | Name | Coverage | Blocks | Detects | Cost | Status |",
        "| --- | --- | --- | ---: | ---: | --- | --- |",
    ]
    for control in result["controls"]:
        status = "enabled" if control["enabled"] else "disabled"
        lines.append(
            f"| {_cell(control['id'])} | {_cell(control['name'])} | {_cell(', '.join(control['techniques']))} | "
            f"{_num(control['blocks'])} | {_num(control['detects'])} | {_cell(control['cost'])} | {status} |"
        )

    lines += [
        "",
        "## Control ranking (what-if: disable one control)",
        "",
        "| Rank | Control | Breach reduction (pp) | Detection increase (pp) | Score after | Cost |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for index, recommendation in enumerate(result["recommendations"], 1):
        lines.append(
            f"| {index} | {_cell(recommendation['name'])} ({_cell(recommendation['control'])}) | "
            f"{_num(recommendation['breach_reduction_pp'])} | {_num(recommendation['detection_increase_pp'])} | "
            f"{_num(recommendation['score_after'])} | {_cell(recommendation['cost'])} |"
        )
    if not result["recommendations"]:
        lines.append("| - | No enabled controls | 0.00 | 0.00 | 0.00 | - |")

    notes = result.get("notes", [])
    lines += ["", "## Notes", ""]
    lines += [f"- {_cell(note)}" for note in notes] if notes else ["- None"]
    return "\n".join(lines) + "\n"


def _html_safe_json(payload: dict[str, Any]) -> str:
    """Escape characters that can terminate a script tag or confuse parsers."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_html(result: dict[str, Any] | None) -> str:
    """Embed data in the viewer, or return the empty upload shell."""
    shell = VIEWER_PATH.read_text(encoding="utf-8")
    if result is None:
        return shell
    if DATA_MARKER not in shell:
        raise RuntimeError("viewer.html is missing the TACTICSIM_DATA marker")
    return shell.replace(DATA_MARKER, f"/*TACTICSIM_DATA*/{_html_safe_json(result)}", 1)
