"""Probability math, path enumeration, simulation and what-if ranking."""

from __future__ import annotations

import copy

import pytest

from tacticsim.importer import import_scenario
from tacticsim.models import (
    Asset,
    Control,
    Cost,
    Criticality,
    Exposure,
    Link,
    LinkKind,
    Scenario,
    Technique,
    rate,
)
from tacticsim.simulation import (
    analyze,
    enumerate_paths,
    effective_probabilities,
    rank_controls,
    simulate,
)


def _tiny_scenario(probability: float = 1.0) -> Scenario:
    return Scenario(
        name="Tiny",
        seed=1,
        runs=100,
        assets=(
            Asset("edge", "Edge", Exposure.INTERNET, Criticality.MEDIUM),
            Asset("crown", "Crown", Exposure.INTERNAL, Criticality.CRITICAL),
        ),
        techniques=(
            Technique("T1", "Step", "edge", "initial-access", probability, 0.0, 5),
            Technique("T2", "Goal", "crown", "impact", probability, 0.0, 7),
        ),
        controls=(),
        links=(Link("edge", "crown", LinkKind.NETWORK),),
    )


def test_effective_probabilities_combine_controls():
    technique = Technique("T1", "Phish", "a", "initial-access", 0.8, 0.2, 10)
    controls = (
        Control("C1", "Sandbox", ("T1",), 0.5, 0.5, Cost.LOW),
        Control("C2", "Filter", ("T1",), 0.25, 0.25, Cost.MEDIUM),
        Control("C3", "Unrelated", ("T9",), 1.0, 1.0, Cost.HIGH),
    )
    p_eff, d_eff = effective_probabilities(technique, controls)
    assert p_eff == pytest.approx(0.8 * 0.5 * 0.75)
    assert d_eff == pytest.approx(1 - 0.8 * 0.5 * 0.75)

    absolute = Technique("T2", "Certain", "a", "x", 1.0, 1.0, 0)
    p_eff, d_eff = effective_probabilities(absolute, (Control("C4", "Full", ("T2",), 1.0, 1.0, Cost.LOW),))
    assert (p_eff, d_eff) == (0.0, 1.0)


def test_disabled_controls_are_excluded(sample_scenario):
    technique = sample_scenario.techniques[0]
    enabled = sample_scenario.controls
    disabled = tuple(
        Control(c.id, c.name, c.techniques, c.blocks, c.detects, c.cost, False) for c in enabled
    )
    p_with, d_with = effective_probabilities(technique, enabled)
    p_without, d_without = effective_probabilities(technique, disabled)
    assert p_without > p_with
    assert d_without < d_with
    assert p_without == pytest.approx(technique.probability)


def test_enumerate_paths_respects_targets_and_limits(sample_scenario):
    paths = enumerate_paths(sample_scenario)
    assert ("mail-01", "dc-01") in paths
    assert ("vpn-02", "ws-03", "dc-01") in paths
    assert all(len(path) <= 6 for path in paths)
    assert all(path[-1] in {"ws-03", "file-01", "dc-01"} for path in paths)
    assert all(path[0] in {"mail-01", "vpn-02"} for path in paths)
    assert enumerate_paths(sample_scenario, max_paths=2) == paths[:2]


def test_internet_facing_target_is_a_single_asset_path(sample_payload):
    payload = copy.deepcopy(sample_payload)
    payload["assets"][0]["criticality"] = "critical"
    scenario = import_scenario(payload)
    assert ("mail-01",) in enumerate_paths(scenario)


def test_monte_carlo_is_deterministic_for_fixed_seed(sample_scenario):
    first = analyze(sample_scenario, seed=42)
    second = analyze(sample_scenario, seed=42)
    assert first == second
    assert first["summary"]["seed"] == 42
    assert first["summary"]["runs"] == 500
    assert 0.0 <= first["summary"]["score"] <= 10.0


def test_simulate_extreme_probabilities_and_timing():
    certain = simulate(_tiny_scenario(1.0))
    assert certain.breach_probability == 1.0
    assert certain.detected_probability == 0.0
    assert certain.median_time_min == 12.0
    assert all(outcome.breached for outcome in certain.outcomes)

    impossible = simulate(_tiny_scenario(0.0))
    assert impossible.breach_probability == 0.0
    assert impossible.median_time_min == 0.0
    assert all(outcome.stopped_at == "edge" for outcome in impossible.outcomes)


def test_disable_controls_increases_breach_probability(sample_scenario):
    base = analyze(sample_scenario)
    disabled = analyze(sample_scenario, disable=["C01", "C02", "C05", "C06"])
    assert disabled["summary"]["score"] >= base["summary"]["score"]
    assert disabled["summary"]["breach_probability"] > base["summary"]["breach_probability"]
    by_id = {control["id"]: control for control in disabled["controls"]}
    assert not by_id["C01"]["enabled"]
    assert by_id["C03"]["enabled"]
    row = next(row for row in disabled["techniques"] if row["id"] == "T01")
    assert row["effective_probability"] == pytest.approx(0.9)


def test_rank_controls_is_sorted_and_reflects_contribution(sample_scenario):
    base = analyze(sample_scenario)
    ranking = rank_controls(sample_scenario)
    assert len(ranking) == len(sample_scenario.controls)
    reductions = [row["breach_reduction_pp"] for row in ranking]
    assert reductions == sorted(reductions, reverse=True)
    assert ranking[0]["control"] in {"C01", "C05"}
    by_id = {row["control"]: row for row in ranking}
    assert by_id["C01"]["breach_reduction_pp"] > 0
    assert by_id["C01"]["score_after"] > base["summary"]["score"]
    assert by_id["C02"]["breach_reduction_pp"] <= by_id["C01"]["breach_reduction_pp"]
    assert by_id["C03"]["detection_increase_pp"] > 0  # EDR adds detection, not blocking
    assert all(row["cost"] in {"low", "medium", "high"} for row in ranking)


def test_rating_thresholds():
    assert [rate(value) for value in (0, 0.1, 4, 7, 9)] == ["none", "low", "medium", "high", "critical"]
