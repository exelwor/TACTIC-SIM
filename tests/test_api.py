"""All FastAPI endpoints via TestClient."""

from __future__ import annotations

import copy


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "tool": "tactic-sim", "version": "0.1.0"}


def test_root_returns_empty_shell(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Load sample" in response.text
    assert "/*TACTICSIM_DATA*/null" in response.text


def test_sample_endpoint(client):
    response = client.get("/api/sample")
    assert response.status_code == 200
    payload = response.json()
    assert payload["seed"] == 42
    assert len(payload["assets"]) == 5


def test_analyze_and_history_endpoints(client, sample_payload):
    response = client.post("/api/analyze", json=sample_payload)
    assert response.status_code == 200
    result = response.json()
    assert isinstance(result["id"], int)
    assert result["summary"]["runs"] == 500

    history = client.get("/api/analyses")
    assert history.status_code == 200
    assert history.json()[0]["id"] == result["id"]
    assert "score" in history.json()[0]

    fetched = client.get(f"/api/analyses/{result['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == result
    assert client.get("/api/analyses/99999").status_code == 404


def test_report_endpoints(client, sample_payload):
    analysis_id = client.post("/api/analyze", json=sample_payload).json()["id"]
    html = client.get(f"/api/analyses/{analysis_id}/report.html")
    assert html.status_code == 200
    assert "Control ranking" in html.text
    assert "/*TACTICSIM_DATA*/null" not in html.text
    markdown = client.get(f"/api/analyses/{analysis_id}/report.md")
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "## Simulation summary" in markdown.text


def test_validation_error_shape(client, sample_payload):
    payload = copy.deepcopy(sample_payload)
    payload["techniques"][0]["detection_probability"] = 3
    payload["controls"][0]["id"] = "C02"
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert set(detail) == {"errors"}
    assert any("techniques[0].detection_probability" in error for error in detail["errors"])
    assert any("controls[1].id" in error and "duplicate" in error for error in detail["errors"])

    bad_json = client.post(
        "/api/analyze", content=b"{nope", headers={"Content-Type": "application/json"}
    )
    assert bad_json.status_code == 422
    assert bad_json.json()["detail"]["errors"][0].startswith("$: invalid JSON")


def test_analyze_query_parameters(client, sample_payload):
    response = client.post("/api/analyze?runs=120&seed=7&disable=C01,C05", json=sample_payload)
    assert response.status_code == 200
    result = response.json()
    assert result["summary"]["runs"] == 120
    assert result["summary"]["seed"] == 7
    controls = {row["id"]: row for row in result["controls"]}
    assert not controls["C01"]["enabled"] and not controls["C05"]["enabled"]

    invalid = client.post("/api/analyze?runs=99999", json=sample_payload)
    assert invalid.status_code == 422


def test_delete_endpoint(client, sample_payload):
    analysis_id = client.post("/api/analyze", json=sample_payload).json()["id"]
    response = client.delete(f"/api/analyses/{analysis_id}")
    assert response.status_code == 200
    assert response.json() == {"deleted": True, "id": analysis_id}
    assert client.get(f"/api/analyses/{analysis_id}").status_code == 404
    assert client.delete(f"/api/analyses/{analysis_id}").status_code == 404


def test_documentation_is_available(client):
    assert client.get("/openapi.json").status_code == 200
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()
