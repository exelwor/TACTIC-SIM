"""Shared offline fixtures for the TACTIC SIM test suite."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tacticsim.importer import import_scenario

SAMPLE_PATH = Path(__file__).resolve().parents[1] / "src" / "tacticsim" / "data" / "sample.json"


@pytest.fixture
def sample_path() -> Path:
    return SAMPLE_PATH


@pytest.fixture
def sample_payload() -> dict:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def sample_scenario(sample_payload):
    return import_scenario(sample_payload)


@pytest.fixture
def client(tmp_path):
    from tacticsim.api import create_app

    with TestClient(create_app(str(tmp_path / "history.db"))) as test_client:
        yield test_client
