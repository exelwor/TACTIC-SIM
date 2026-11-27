"""Import scenarios from mappings, paths or raw JSON bytes.

Any problem found while decoding or validating is reported as one
:class:`ScenarioValidationError` carrying a list of JSON-path-prefixed errors.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tacticsim.normalization import ScenarioValidationError, normalize_scenario

TacticSimValidationError = ScenarioValidationError

__all__ = ["ScenarioValidationError", "TacticSimValidationError", "import_scenario"]


def _decode(source: Mapping[str, Any] | str | bytes | os.PathLike[str]) -> Any:
    if isinstance(source, Mapping):
        return source
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source).decode("utf-8")
    elif isinstance(source, (str, os.PathLike)):
        text = os.fspath(source)
        path = Path(text)
        if path.is_file():
            raw = path.read_text(encoding="utf-8")
        elif text.strip().startswith(("{", "[")):
            raw = text.strip()
        else:
            raise ScenarioValidationError([f"$: source is not a readable file: {text}"])
    else:
        raise ScenarioValidationError([f"$: unsupported source type {type(source).__name__}"])

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ScenarioValidationError(
            [f"$: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]
        ) from None
    except UnicodeDecodeError as exc:
        raise ScenarioValidationError([f"$: source is not valid UTF-8: {exc.reason}"]) from None


def import_scenario(source: Mapping[str, Any] | str | bytes | os.PathLike[str]):
    """Load and validate a scenario. Accepts a dict, a file path or JSON bytes."""
    return normalize_scenario(_decode(source))
