"""The domain engine: control-adjusted probabilities, paths and Monte Carlo.

Everything here is a pure function of the supplied :class:`Scenario`. There are
no network calls, no host probing and no side effects. A fixed seed always
produces the same outcomes, which makes what-if comparisons fair.
"""

from __future__ import annotations

import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import networkx as nx

from tacticsim.models import Control, Criticality, Exposure, Scenario, Technique, rate

DEFAULT_RUNS = 500
MAX_RUNS = 10_000
MAX_PATH_ASSETS = 6
MAX_PATHS = 1000
TOP_PATHS = 10


def clamp(value: float) -> float:
    """Clamp a probability into the closed unit interval."""
    return min(1.0, max(0.0, value))


def covering_controls(technique: Technique, controls: Sequence[Control]) -> tuple[Control, ...]:
    """Return enabled controls whose coverage includes ``technique.id``."""
    return tuple(control for control in controls if control.enabled and technique.id in control.techniques)


def effective_probabilities(technique: Technique, controls: Sequence[Control]) -> tuple[float, float]:
    """Return ``(p_eff, d_eff)`` for one technique.

    ``p_eff = p * product(1 - control.blocks)`` and
    ``d_eff = 1 - (1 - d) * product(1 - control.detects)``. Results are clamped
    to [0, 1]. Disabled controls do not contribute.
    """
    covering = covering_controls(technique, controls)
    success = technique.probability
    miss_detection = 1.0 - technique.detection_probability
    for control in covering:
        success *= 1.0 - control.blocks
        miss_detection *= 1.0 - control.detects
    return clamp(success), clamp(1.0 - miss_detection)


def build_graph(scenario: Scenario) -> nx.DiGraph:
    """Build a directed graph of assets and their declared links."""
    graph = nx.DiGraph()
    for asset in scenario.assets:
        graph.add_node(asset.id)
    for link in scenario.links:
        if link.source not in graph or link.target not in graph:
            continue
        graph.add_edge(link.source, link.target, kind=link.kind.value)
        if link.bidirectional:
            graph.add_edge(link.target, link.source, kind=link.kind.value)
    return graph


def enumerate_paths(
    scenario: Scenario,
    *,
    max_assets: int = MAX_PATH_ASSETS,
    max_paths: int = MAX_PATHS,
) -> list[tuple[str, ...]]:
    """Enumerate simple paths from internet assets to high-value assets.

    ``max_assets`` limits the number of assets in a path (cutoff of 6 by
    default) and ``max_paths`` caps the result at 1000. Ordering is stable.
    """
    graph = build_graph(scenario)
    sources = [asset.id for asset in scenario.assets if asset.exposure is Exposure.INTERNET]
    targets = [asset.id for asset in scenario.assets if asset.criticality.rank >= Criticality.HIGH.rank]
    found: set[tuple[str, ...]] = set()
    for source in sources:
        for target in targets:
            if source == target:
                found.add((source,))
                continue
            if source not in graph or target not in graph or not nx.has_path(graph, source, target):
                continue
            for path in nx.all_simple_paths(graph, source, target, cutoff=max_assets):
                if len(path) <= max_assets:
                    found.add(tuple(path))
    ordered = sorted(found, key=lambda path: (len(path), path))
    return ordered[:max_paths]


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """One simulated attack run."""

    path: tuple[str, ...]
    breached: bool
    detected: bool
    minutes: float
    stopped_at: str


@dataclass(frozen=True, slots=True)
class SimulationStats:
    """Aggregates for a batch of seeded runs."""

    outcomes: tuple[RunOutcome, ...]
    paths: tuple[tuple[str, ...], ...]
    seed: int
    runs: int

    @property
    def breaches(self) -> tuple[RunOutcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.breached)

    @property
    def breach_probability(self) -> float:
        return len(self.breaches) / self.runs if self.runs else 0.0

    @property
    def detected_probability(self) -> float:
        """Share of all runs that ended in a detected breach."""
        return sum(1 for outcome in self.breaches if outcome.detected) / self.runs if self.runs else 0.0

    @property
    def detection_rate(self) -> float:
        """Share of successful breaches that were detected."""
        breaches = self.breaches
        return sum(1 for outcome in breaches if outcome.detected) / len(breaches) if breaches else 0.0

    @property
    def median_time_min(self) -> float:
        times = [outcome.minutes for outcome in self.breaches]
        return round(statistics.median(times), 2) if times else 0.0


def simulate(
    scenario: Scenario,
    *,
    controls: Sequence[Control] | None = None,
    paths: Sequence[tuple[str, ...]] | None = None,
    runs: int | None = None,
    seed: int | None = None,
) -> SimulationStats:
    """Run a seeded Monte Carlo simulation over the supplied paths.

    Each run picks one path uniformly, then walks it in order. For each asset
    the first technique declared for that asset is used; a failed roll stops
    the run, a successful roll adds detection and elapsed time. All randomness
    comes from a single ``random.Random(seed)`` instance.
    """
    active_controls = scenario.controls if controls is None else controls
    active_paths = enumerate_paths(scenario) if paths is None else paths
    count = scenario.runs if runs is None else _coerce_runs(runs)
    chosen_seed = scenario.seed if seed is None else _coerce_seed(seed)

    first_by_asset: dict[str, Technique] = {}
    for technique in scenario.techniques:
        first_by_asset.setdefault(technique.asset, technique)
    effective = {tech.id: effective_probabilities(tech, active_controls) for tech in scenario.techniques}

    rng = random.Random(chosen_seed)
    outcomes: list[RunOutcome] = []
    path_list = list(active_paths)
    if path_list:
        for _ in range(count):
            path = tuple(rng.choice(path_list))
            minutes = 0.0
            detected = False
            failed_at = ""
            for asset_id in path:
                technique = first_by_asset.get(asset_id)
                if technique is None:
                    continue
                p_eff, d_eff = effective[technique.id]
                if rng.random() >= p_eff:
                    failed_at = asset_id
                    break
                if rng.random() < d_eff:
                    detected = True
                minutes += technique.time_minutes
            outcomes.append(
                RunOutcome(
                    path=path,
                    breached=not failed_at,
                    detected=not failed_at and detected,
                    minutes=minutes,
                    stopped_at=failed_at or path[-1],
                )
            )

    return SimulationStats(
        outcomes=tuple(outcomes),
        paths=tuple(tuple(path) for path in active_paths),
        seed=chosen_seed,
        runs=count,
    )


def _coerce_runs(value: int) -> int:
    try:
        runs = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("runs must be an integer between 1 and 10000") from exc
    if not 1 <= runs <= MAX_RUNS:
        raise ValueError("runs must be an integer between 1 and 10000")
    return runs


def _coerce_seed(value: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("seed must be an integer") from exc


def _disable_ids(disable: str | Iterable[str] | None) -> frozenset[str]:
    if disable is None:
        return frozenset()
    parts = disable.split(",") if isinstance(disable, str) else list(disable)
    return frozenset(str(part).strip() for part in parts if str(part).strip())


def apply_disable(scenario: Scenario, disable: str | Iterable[str] | None = ()) -> tuple[Scenario, tuple[str, ...]]:
    """Return a scenario copy with the requested controls disabled."""
    requested = _disable_ids(disable)
    unknown = tuple(sorted(requested - {control.id for control in scenario.controls}))
    controls = tuple(
        replace(control, enabled=False) if control.id in requested else control for control in scenario.controls
    )
    return replace(scenario, controls=controls), unknown


def rank_controls(
    scenario: Scenario,
    *,
    runs: int | None = None,
    seed: int | None = None,
    base: SimulationStats | None = None,
) -> list[dict[str, object]]:
    """Re-run the simulation with each control disabled, one at a time.

    ``breach_reduction_pp`` is the increase in breach probability when the
    control is removed, i.e. the protection it contributes. ``detection_increase_pp``
    is the drop in the share of breaches detected when it is removed; using the
    conditional detection rate keeps blocking controls from inflating it.
    ``score_after`` is the score of the what-if run *without* the control.
    Results are sorted by breach reduction, then detection contribution, then id.
    """
    count = scenario.runs if runs is None else _coerce_runs(runs)
    chosen_seed = scenario.seed if seed is None else _coerce_seed(seed)
    baseline = base or simulate(scenario, runs=count, seed=chosen_seed)
    ranking: list[dict[str, object]] = []
    for control in scenario.controls:
        if not control.enabled:
            continue
        without = tuple(
            replace(item, enabled=False) if item.id == control.id else item for item in scenario.controls
        )
        alternative = simulate(scenario, controls=without, paths=baseline.paths, runs=count, seed=chosen_seed)
        ranking.append(
            {
                "control": control.id,
                "name": control.name,
                "breach_reduction_pp": round((alternative.breach_probability - baseline.breach_probability) * 100, 2),
                "detection_increase_pp": round((baseline.detection_rate - alternative.detection_rate) * 100, 2),
                "score_after": round(alternative.breach_probability * 10, 2),
                "cost": control.cost.value,
            }
        )
    ranking.sort(
        key=lambda row: (
            -float(row["breach_reduction_pp"]),
            -float(row["detection_increase_pp"]),
            row["control"],
        )
    )
    return ranking


def _path_rows(stats: SimulationStats) -> list[dict[str, object]]:
    attempts: Counter[tuple[str, ...]] = Counter(outcome.path for outcome in stats.outcomes)
    breaches: Counter[tuple[str, ...]] = Counter(outcome.path for outcome in stats.breaches)
    detections: Counter[tuple[str, ...]] = Counter(
        outcome.path for outcome in stats.breaches if outcome.detected
    )
    times: dict[tuple[str, ...], list[float]] = defaultdict(list)
    for outcome in stats.breaches:
        times[outcome.path].append(outcome.minutes)
    rows = [
        {
            "nodes": list(path),
            "length": len(path),
            "attempts": attempts[path],
            "breaches": breaches[path],
            "detections": detections[path],
            "success_rate": round(breaches[path] / attempts[path], 4) if attempts[path] else 0.0,
            "median_time_min": round(statistics.median(times[path]), 2) if times[path] else 0.0,
        }
        for path in stats.paths
    ]
    rows.sort(key=lambda row: (-int(row["breaches"]), -int(row["attempts"]), row["nodes"]))
    return rows[:TOP_PATHS]


def analyze(
    scenario: Scenario,
    *,
    runs: int | None = None,
    seed: int | None = None,
    disable: str | Iterable[str] | None = (),
) -> dict[str, object]:
    """Analyze a scenario and return the domain part of the JSON contract."""
    count = scenario.runs if runs is None else _coerce_runs(runs)
    chosen_seed = scenario.seed if seed is None else _coerce_seed(seed)
    working, unknown = apply_disable(scenario, disable)
    notes: list[str] = list(scenario.notes)

    for control in scenario.controls:
        if not control.enabled:
            notes.append(f"Control {control.id} is disabled in the scenario data")
    for control_id in unknown:
        notes.append(f"Ignored unknown control id in disable: {control_id}")

    first_by_asset: dict[str, str] = {}
    for technique in working.techniques:
        first_by_asset.setdefault(technique.asset, technique.id)
    skipped = len(working.techniques) - len(first_by_asset)
    if skipped:
        notes.append(
            "Only the first technique per asset is simulated; "
            f"{skipped} additional technique(s) were listed but not used"
        )

    paths = enumerate_paths(working)
    stats = simulate(working, paths=paths, runs=count, seed=chosen_seed)
    if not paths:
        notes.append("No path from an internet-facing asset to a high/critical asset was found")

    active_controls = tuple(control for control in working.controls if control.enabled)
    technique_rows: list[dict[str, object]] = []
    for technique in working.techniques:
        p_eff, d_eff = effective_probabilities(technique, active_controls)
        technique_rows.append(
            {
                "id": technique.id,
                "name": technique.name,
                "asset": technique.asset,
                "tactic": technique.tactic,
                "probability": round(technique.probability, 4),
                "detection_probability": round(technique.detection_probability, 4),
                "time_minutes": technique.time_minutes,
                "effective_probability": round(p_eff, 4),
                "effective_detection_probability": round(d_eff, 4),
                "controls": [control.id for control in covering_controls(technique, active_controls)],
                "simulated": first_by_asset.get(technique.asset) == technique.id,
            }
        )

    asset_rows: list[dict[str, object]] = []
    for asset in working.assets:
        asset_rows.append(
            {
                "id": asset.id,
                "name": asset.name,
                "exposure": asset.exposure.value,
                "criticality": asset.criticality.value,
                "techniques": [technique.id for technique in working.techniques if technique.asset == asset.id],
                "is_entry": asset.exposure is Exposure.INTERNET,
                "is_target": asset.criticality.rank >= Criticality.HIGH.rank,
            }
        )

    control_rows: list[dict[str, object]] = [
        {
            "id": control.id,
            "name": control.name,
            "techniques": list(control.techniques),
            "blocks": round(control.blocks, 4),
            "detects": round(control.detects, 4),
            "cost": control.cost.value,
            "enabled": control.enabled,
        }
        for control in working.controls
    ]

    breach_probability = stats.breach_probability
    score = round(breach_probability * 10, 2)
    recommendations = rank_controls(working, runs=count, seed=chosen_seed, base=stats)
    summary: Mapping[str, object] = {
        "score": score,
        "rating": rate(score),
        "runs": count,
        "seed": chosen_seed,
        "breach_probability": round(breach_probability, 4),
        "detected_probability": round(stats.detected_probability, 4),
        "median_time_min": stats.median_time_min,
        "paths": len(paths),
    }

    return {
        "summary": dict(summary),
        "assets": asset_rows,
        "techniques": technique_rows,
        "controls": control_rows,
        "paths": _path_rows(stats),
        "recommendations": recommendations,
        "notes": notes,
    }
