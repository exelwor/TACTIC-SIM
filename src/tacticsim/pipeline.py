"""The single JSON contract shared by CLI, reports, API and Web UI."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from tacticsim import __version__
from tacticsim.importer import import_scenario
from tacticsim.simulation import analyze as analyze_scenario


def analyze(
    source: Mapping[str, Any] | str | bytes,
    *,
    runs: int | None = None,
    seed: int | None = None,
    disable: str | Iterable[str] | None = (),
) -> dict[str, Any]:
    """Import, validate and simulate; return the stable result document."""
    scenario = import_scenario(source)
    domain = analyze_scenario(scenario, runs=runs, seed=seed, disable=disable)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {
        "schema": 1,
        "tool_version": __version__,
        "name": scenario.name,
        "generated_at": generated_at,
        "notes": domain["notes"],
        "summary": domain["summary"],
        "assets": domain["assets"],
        "techniques": domain["techniques"],
        "controls": domain["controls"],
        "paths": domain["paths"],
        "recommendations": domain["recommendations"],
    }
