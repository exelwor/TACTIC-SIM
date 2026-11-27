"""Validation, synonyms and importer input forms."""

from __future__ import annotations

import copy
import json

import pytest

from tacticsim.importer import ScenarioValidationError, import_scenario
from tacticsim.models import Criticality, Cost, Exposure, LinkKind


def test_sample_normalizes_defaults_and_enums(sample_scenario):
    assert sample_scenario.name == "Phishing to domain admin"
    assert sample_scenario.seed == 42
    assert sample_scenario.runs == 500
    assert sample_scenario.assets[0].exposure is Exposure.INTERNET
    assert sample_scenario.assets[2].exposure is Exposure.INTERNAL
    assert sample_scenario.assets[-1].criticality is Criticality.CRITICAL
    assert sample_scenario.links[0].kind is LinkKind.NETWORK
    assert sample_scenario.controls[0].cost is Cost.MEDIUM
    assert Criticality.CRITICAL.rank > Criticality.HIGH.rank > Criticality.MEDIUM.rank
    assert Exposure.INTERNET.rank > Exposure.INTERNAL.rank
    assert Cost.LOW.rank < Cost.HIGH.rank


def test_synonyms_and_unknown_extra_fields(sample_payload):
    payload = copy.deepcopy(sample_payload)
    payload["assets"][0]["exposure"] = "external"
    payload["assets"][1]["criticality"] = "crit"
    payload["controls"][0]["cost"] = "cheap"
    payload["links"][0]["kind"] = "creds"
    payload["assets"][0]["unexpected"] = {"ignored": True}
    payload["techniques"][0]["tactic_alias"] = "phishing"

    scenario = import_scenario(payload)
    assert scenario.assets[0].exposure is Exposure.INTERNET
    assert scenario.assets[1].criticality is Criticality.CRITICAL
    assert scenario.controls[0].cost is Cost.LOW
    assert scenario.links[0].kind is LinkKind.CREDENTIALS
    assert any("assets[0].exposure" in note for note in scenario.notes)
    assert len(scenario.notes) == 4


def test_all_errors_are_reported_with_json_paths(sample_payload):
    payload = copy.deepcopy(sample_payload)
    del payload["assets"][0]["id"]
    payload["techniques"][0]["probability"] = 1.5
    payload["techniques"][1]["id"] = "T01"
    payload["controls"][0]["techniques"] = ["T99"]
    payload["links"][0]["source"] = "missing-asset"
    payload["runs"] = 0
    payload["seed"] = "forty-two"

    with pytest.raises(ScenarioValidationError) as exc_info:
        import_scenario(payload)

    errors = exc_info.value.errors
    assert any(error.startswith("assets[0].id:") for error in errors)
    assert any(error.startswith("techniques[0].probability:") for error in errors)
    assert any(error.startswith("techniques[1].id:") and "duplicate" in error for error in errors)
    assert any(error.startswith("controls[0].techniques[0]:") for error in errors)
    assert any(error.startswith("links[0].source:") for error in errors)
    assert any(error.startswith("runs:") for error in errors)
    assert any(error.startswith("seed:") for error in errors)
    assert len(errors) >= 7


def test_missing_required_and_bad_types(sample_payload):
    payload = copy.deepcopy(sample_payload)
    del payload["controls"]
    del payload["links"]
    payload["assets"] = "not a list"
    payload["techniques"][2]["time_minutes"] = -5

    with pytest.raises(ScenarioValidationError) as exc_info:
        import_scenario(payload)
    errors = exc_info.value.errors
    assert "controls: required field is missing" in errors
    assert "links: required field is missing" in errors
    assert any(error.startswith("assets:") for error in errors)
    assert any(error.startswith("techniques[2].time_minutes:") for error in errors)

    other = copy.deepcopy(sample_payload)
    other["controls"][0]["enabled"] = "yes"
    with pytest.raises(ScenarioValidationError) as exc_info:
        import_scenario(other)
    assert any(error.startswith("controls[0].enabled:") for error in exc_info.value.errors)


def test_unknown_enum_values(sample_payload):
    payload = copy.deepcopy(sample_payload)
    payload["assets"][0]["exposure"] = "orbit"
    payload["controls"][0]["cost"] = "free"
    payload["links"][0]["kind"] = "magic"

    with pytest.raises(ScenarioValidationError) as exc_info:
        import_scenario(payload)
    assert len([error for error in exc_info.value.errors if "unknown value" in error]) == 3


def test_importer_accepts_mapping_path_and_bytes(sample_payload, sample_path):
    from_dict = import_scenario(sample_payload)
    from_path = import_scenario(sample_path)
    from_bytes = import_scenario(json.dumps(sample_payload).encode("utf-8"))
    assert (from_dict.seed, from_dict.runs, len(from_dict.assets)) == (42, 500, 5)
    assert from_path == from_dict
    assert from_bytes == from_dict

    with pytest.raises(ScenarioValidationError) as exc_info:
        import_scenario(b"{not json")
    assert exc_info.value.errors[0].startswith("$: invalid JSON")
