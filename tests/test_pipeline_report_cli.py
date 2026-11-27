"""Pipeline contract, reports and the command line interface."""

from __future__ import annotations

import copy
import json

from tacticsim import __version__
from tacticsim.cli import main
from tacticsim.pipeline import analyze
from tacticsim.report import DATA_MARKER, render_html, render_markdown


def test_pipeline_contract(sample_payload, sample_path):
    result = analyze(sample_payload)
    assert result["schema"] == 1
    assert result["tool_version"] == __version__
    assert result["name"] == "Phishing to domain admin"
    assert result["generated_at"].endswith("Z")
    assert set(result) == {
        "schema", "tool_version", "name", "generated_at", "notes", "summary",
        "assets", "techniques", "controls", "paths", "recommendations",
    }
    assert set(result["summary"]) == {
        "score", "rating", "runs", "seed", "breach_probability",
        "detected_probability", "median_time_min", "paths",
    }
    assert all("effective_probability" in row for row in result["techniques"])
    assert all("breach_reduction_pp" in row for row in result["recommendations"])
    assert analyze(sample_path)["summary"]["score"] == result["summary"]["score"]


def test_pipeline_is_reproducible_for_a_fixed_seed(sample_payload):
    first = analyze(sample_payload, runs=120, seed=7)
    second = analyze(sample_payload, runs=120, seed=7)
    first.pop("generated_at")
    second.pop("generated_at")
    assert first == second


def test_markdown_report_has_all_sections(sample_payload):
    report = render_markdown(analyze(sample_payload))
    for heading in (
        "# TACTIC SIM report:", "## Simulation summary", "## Attack paths (top 10)",
        "## Techniques and control-adjusted probabilities", "## Controls",
        "## Control ranking (what-if: disable one control)", "## Notes",
    ):
        assert heading in report
    assert "Phishing attachment" in report
    assert "Mail sandbox" in report
    assert "breach probability" in report.lower()


def test_html_report_embeds_escaped_json_and_shell_has_upload(sample_payload):
    shell = render_html(None)
    assert DATA_MARKER in shell
    assert "Load sample" in shell and 'type="file"' in shell
    assert "http://" not in shell and "https://" not in shell

    result = analyze(sample_payload)
    result["name"] = "<img src=x onerror=alert(1)>&\u2028"
    html = render_html(result)
    assert DATA_MARKER not in html
    assert "\\u003cimg" in html
    assert "\\u0026" in html
    assert "\\u2028" in html
    assert "<img src=x" not in html
    assert "Phishing attachment" in html


def test_cli_sample_validate_and_analyze_outputs(sample_payload, tmp_path, capsys):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps(sample_payload), encoding="utf-8")
    html_file = tmp_path / "report.html"
    md_file = tmp_path / "report.md"
    json_file = tmp_path / "result.json"

    assert main(["sample"]) == 0
    assert "Phishing to domain admin" in capsys.readouterr().out
    assert main(["validate", str(scenario_file)]) == 0
    assert "OK:" in capsys.readouterr().out
    assert main([
        "analyze", str(scenario_file), "--runs", "100", "--seed", "7",
        "-o", str(html_file), "--md", str(md_file), "--json", str(json_file),
    ]) == 0
    assert "score" in capsys.readouterr().out
    result = json.loads(json_file.read_text(encoding="utf-8"))
    assert result["summary"]["runs"] == 100
    assert result["summary"]["seed"] == 7
    assert "<!doctype html>" in html_file.read_text(encoding="utf-8").lower()
    assert "Control ranking" in md_file.read_text(encoding="utf-8")


def test_cli_fail_on_threshold(sample_payload, tmp_path, capsys):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps(sample_payload), encoding="utf-8")
    assert main(["analyze", str(scenario_file), "--fail-on", "11"]) == 0
    capsys.readouterr()
    assert main(["analyze", str(scenario_file), "--fail-on", "0"]) == 1
    captured = capsys.readouterr()
    assert "FAIL:" in captured.err


def test_cli_disable_and_validation_errors(sample_payload, tmp_path, capsys):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps(sample_payload), encoding="utf-8")
    result_file = tmp_path / "result.json"
    assert main([
        "analyze", str(scenario_file), "--disable", "C01,C05", "--json", str(result_file),
    ]) == 0
    result = json.loads(result_file.read_text(encoding="utf-8"))
    controls = {row["id"]: row for row in result["controls"]}
    assert not controls["C01"]["enabled"] and not controls["C05"]["enabled"]
    assert controls["C02"]["enabled"]

    broken = copy.deepcopy(sample_payload)
    broken["techniques"][0]["probability"] = 2
    broken_file = tmp_path / "broken.json"
    broken_file.write_text(json.dumps(broken), encoding="utf-8")
    assert main(["validate", str(broken_file)]) == 1
    assert "techniques[0].probability" in capsys.readouterr().err
    assert main(["analyze", str(broken_file)]) == 1


def test_cli_rejects_invalid_run_count(sample_payload, tmp_path, capsys):
    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps(sample_payload), encoding="utf-8")
    assert main(["analyze", str(scenario_file), "--runs", "0"]) == 1
    assert "runs must be" in capsys.readouterr().err


def test_pipeline_unknown_disable_is_reported(sample_payload):
    result = analyze(sample_payload, disable="C01,NOPE")
    assert any("NOPE" in note for note in result["notes"])
