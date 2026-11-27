"""Synonym mapping, all-at-once validation and immutable scenario models."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from enum import Enum
from typing import Any, TypeVar

from tacticsim.models import Asset, Control, Criticality, Cost, Exposure, Link, LinkKind, Scenario, Technique

E = TypeVar("E", bound=Enum)

EXPOSURE_ALIASES = {
    "external": "internet",
    "public": "internet",
    "internet": "internet",
    "internal": "internal",
    "private": "internal",
    "lan": "internal",
}
CRITICALITY_ALIASES = {
    "info": "low",
    "informational": "low",
    "low": "low",
    "med": "medium",
    "moderate": "medium",
    "medium": "medium",
    "high": "high",
    "crit": "critical",
    "critical": "critical",
}
KIND_ALIASES = {
    "net": "network",
    "network": "network",
    "trust": "trust",
    "trusted": "trust",
    "cred": "credentials",
    "creds": "credentials",
    "credential": "credentials",
    "credentials": "credentials",
}
COST_ALIASES = {
    "cheap": "low",
    "low": "low",
    "med": "medium",
    "medium": "medium",
    "expensive": "high",
    "high": "high",
}


class ScenarioValidationError(ValueError):
    """Raised with every validation error collected in ``errors``."""

    def __init__(self, errors: Iterable[str]):
        self.errors = [str(error) for error in errors]
        super().__init__("; ".join(self.errors))


def _string(
    obj: Mapping[str, Any],
    key: str,
    path: str,
    errors: list[str],
    *,
    required: bool = False,
    default: str = "",
) -> str:
    if key not in obj:
        if required:
            errors.append(f"{path}: required field is missing")
        return default
    value = obj[key]
    if not isinstance(value, str):
        errors.append(f"{path}: must be a string")
        return default
    value = value.strip()
    if not value:
        errors.append(f"{path}: must not be empty")
        return default
    return value


def _boolean(obj: Mapping[str, Any], key: str, path: str, errors: list[str], default: bool) -> bool:
    if key not in obj:
        return default
    value = obj[key]
    if not isinstance(value, bool):
        errors.append(f"{path}: must be a boolean")
        return default
    return value


def _integer(
    obj: Mapping[str, Any],
    key: str,
    path: str,
    errors: list[str],
    *,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if key not in obj:
        return default
    value = obj[key]
    if isinstance(value, bool) or not isinstance(value, int):
        errors.append(f"{path}: must be an integer")
        return default
    if minimum is not None and value < minimum:
        errors.append(f"{path}: must be >= {minimum}")
        return default
    if maximum is not None and value > maximum:
        errors.append(f"{path}: must be <= {maximum}")
        return default
    return value


def _number(
    obj: Mapping[str, Any],
    key: str,
    path: str,
    errors: list[str],
    *,
    required: bool = False,
    default: float = 0.0,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if key not in obj:
        if required:
            errors.append(f"{path}: required field is missing")
        return default
    value = obj[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{path}: must be a number")
        return default
    if not math.isfinite(value):
        errors.append(f"{path}: must be a finite number")
        return default
    if minimum is not None and value < minimum:
        errors.append(f"{path}: must be >= {minimum}")
        return default
    if maximum is not None and value > maximum:
        errors.append(f"{path}: must be <= {maximum}")
        return default
    return float(value)


def _enum(
    obj: Mapping[str, Any],
    key: str,
    enum_cls: type[E],
    aliases: Mapping[str, str],
    path: str,
    errors: list[str],
    notes: list[str],
    *,
    default: E,
) -> E:
    if key not in obj:
        return default
    value = obj[key]
    if not isinstance(value, str):
        errors.append(f"{path}: must be a string")
        return default
    raw = value.strip()
    key_value = aliases.get(raw.lower(), raw.lower())
    try:
        result = enum_cls(key_value)
    except ValueError:
        allowed = ", ".join(member.value for member in enum_cls)
        errors.append(f"{path}: unknown value {value!r}; expected one of {allowed}")
        return default
    if result.value != raw:
        notes.append(f"{path}: normalized {value!r} to {result.value!r}")
    return result


def _array(data: Mapping[str, Any], key: str, errors: list[str]) -> list[tuple[int, Mapping[str, Any]]]:
    if key not in data:
        errors.append(f"{key}: required field is missing")
        return []
    value = data[key]
    if not isinstance(value, list):
        errors.append(f"{key}: must be a list")
        return []
    items: list[tuple[int, Mapping[str, Any]]] = []
    for index, item in enumerate(value):
        if isinstance(item, Mapping):
            items.append((index, item))
        else:
            errors.append(f"{key}[{index}]: must be an object")
    return items


def _unique(value: str, seen: set[str], path: str, errors: list[str]) -> bool:
    if not value:
        return False
    if value in seen:
        errors.append(f"{path}: duplicate id {value!r}")
        return False
    seen.add(value)
    return True


def normalize_scenario(data: Mapping[str, Any]) -> Scenario:
    """Validate and normalize a decoded scenario, reporting every problem at once.

    Unknown extra fields are ignored. JSON paths in errors use the same style as
    ``techniques[2].probability``; ``$`` denotes the document root.
    """
    if not isinstance(data, Mapping):
        raise ScenarioValidationError(["$: scenario must be a JSON object"])

    errors: list[str] = []
    notes: list[str] = []

    name = _string(data, "name", "name", errors, default="Unnamed scenario")
    seed = _integer(data, "seed", "seed", errors, default=42)
    runs = _integer(data, "runs", "runs", errors, default=500, minimum=1, maximum=10000)

    assets: list[Asset] = []
    asset_ids: set[str] = set()
    for index, item in _array(data, "assets", errors):
        path = f"assets[{index}]"
        asset_id = _string(item, "id", f"{path}.id", errors, required=True)
        _unique(asset_id, asset_ids, f"{path}.id", errors)
        asset_name = _string(item, "name", f"{path}.name", errors, default=asset_id or f"asset-{index}")
        exposure = _enum(
            item, "exposure", Exposure, EXPOSURE_ALIASES, f"{path}.exposure", errors, notes, default=Exposure.INTERNAL
        )
        criticality = _enum(
            item,
            "criticality",
            Criticality,
            CRITICALITY_ALIASES,
            f"{path}.criticality",
            errors,
            notes,
            default=Criticality.MEDIUM,
        )
        assets.append(Asset(asset_id, asset_name, exposure, criticality))

    techniques: list[Technique] = []
    technique_ids: set[str] = set()
    for index, item in _array(data, "techniques", errors):
        path = f"techniques[{index}]"
        technique_id = _string(item, "id", f"{path}.id", errors, required=True)
        _unique(technique_id, technique_ids, f"{path}.id", errors)
        technique_name = _string(item, "name", f"{path}.name", errors, default=technique_id or f"technique-{index}")
        asset = _string(item, "asset", f"{path}.asset", errors, required=True)
        if asset and asset not in asset_ids:
            errors.append(f"{path}.asset: unknown asset id {asset!r}")
        tactic = _string(item, "tactic", f"{path}.tactic", errors, default="unknown")
        probability = _number(
            item, "probability", f"{path}.probability", errors, required=True, minimum=0.0, maximum=1.0
        )
        detection = _number(
            item,
            "detection_probability",
            f"{path}.detection_probability",
            errors,
            required=True,
            minimum=0.0,
            maximum=1.0,
        )
        minutes = _number(item, "time_minutes", f"{path}.time_minutes", errors, default=0.0, minimum=0.0)
        techniques.append(Technique(technique_id, technique_name, asset, tactic, probability, detection, minutes))

    controls: list[Control] = []
    control_ids: set[str] = set()
    for index, item in _array(data, "controls", errors):
        path = f"controls[{index}]"
        control_id = _string(item, "id", f"{path}.id", errors, required=True)
        _unique(control_id, control_ids, f"{path}.id", errors)
        control_name = _string(item, "name", f"{path}.name", errors, default=control_id or f"control-{index}")
        covered: list[str] = []
        if "techniques" in item:
            if not isinstance(item["techniques"], list):
                errors.append(f"{path}.techniques: must be a list of technique ids")
            else:
                for pos, technique_id in enumerate(item["techniques"]):
                    ref = f"{path}.techniques[{pos}]"
                    if not isinstance(technique_id, str) or not technique_id.strip():
                        errors.append(f"{ref}: must be a non-empty technique id")
                    elif technique_id not in technique_ids:
                        errors.append(f"{ref}: unknown technique id {technique_id!r}")
                    else:
                        covered.append(technique_id)
        blocks = _number(item, "blocks", f"{path}.blocks", errors, default=0.0, minimum=0.0, maximum=1.0)
        detects = _number(item, "detects", f"{path}.detects", errors, default=0.0, minimum=0.0, maximum=1.0)
        cost = _enum(item, "cost", Cost, COST_ALIASES, f"{path}.cost", errors, notes, default=Cost.MEDIUM)
        enabled = _boolean(item, "enabled", f"{path}.enabled", errors, default=True)
        controls.append(Control(control_id, control_name, tuple(covered), blocks, detects, cost, enabled))

    links: list[Link] = []
    for index, item in _array(data, "links", errors):
        path = f"links[{index}]"
        source = _string(item, "source", f"{path}.source", errors, required=True)
        target = _string(item, "target", f"{path}.target", errors, required=True)
        if source and source not in asset_ids:
            errors.append(f"{path}.source: unknown asset id {source!r}")
        if target and target not in asset_ids:
            errors.append(f"{path}.target: unknown asset id {target!r}")
        kind = _enum(item, "kind", LinkKind, KIND_ALIASES, f"{path}.kind", errors, notes, default=LinkKind.NETWORK)
        bidirectional = _boolean(item, "bidirectional", f"{path}.bidirectional", errors, default=False)
        links.append(Link(source, target, kind, bidirectional))

    if errors:
        raise ScenarioValidationError(errors)

    return Scenario(
        name=name or "Unnamed scenario",
        seed=seed,
        runs=runs,
        assets=tuple(assets),
        techniques=tuple(techniques),
        controls=tuple(controls),
        links=tuple(links),
        notes=tuple(notes),
    )
