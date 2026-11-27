# TACTIC SIM

**Status:** v0.1.0 — offline, deterministic red team / blue team scenario simulator.

> **Ethics and scope.** TACTIC SIM is strictly defensive and offline. It only reads a scenario that you
> supply and simulates it with a seeded pseudo-random number generator. It never scans hosts, probes
> networks, exploits systems or calls external services. Results are training and decision-support
> artefacts, not guarantees about real environments. Use only lab data you are allowed to model.

TACTIC SIM answers questions such as: *given these assets, techniques and controls, how likely is a
simulated attacker to reach a high-value asset, how quickly, how often would we detect it, and which
control actually contributes most?* Every control ranking is produced by a what-if simulation, not by
a guarantee or an authoritative risk assessment.

## Quick start

Requires Python 3.11+ (Python 3.12 in Docker).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

tacticsim sample > scenario.json
tacticsim validate scenario.json
tacticsim analyze scenario.json -o report.html --md report.md --json result.json
```

The CLI prints a one-line summary. `report.html` is self-contained (no CDN, fonts or build step) and
can be opened directly from disk. `--fail-on 4` exits with code **1** when the score is at or above
the threshold (2 for invalid input), for use as a CI gate. Override the scenario settings with `--runs N`, `--seed N` and
`--disable C01,C02`.

## Web app

```bash
tacticsim serve                 # http://127.0.0.1:8000
# or
tacticsim serve --port 9000 --db /tmp/sim.db
```

The page has an upload form and a **Load sample** button; both POST to `/api/analyze` and render the
same result view as a generated report. Search boxes filter paths, techniques and control rankings;
clicking a row opens the detail panel. The same UI is embedded with result data in HTML reports.

**Warning:** there is no authentication, authorization or rate limiting. The server binds to
`127.0.0.1` by default; keep it that way and do not expose it to an untrusted network. Analysis
history is stored in SQLite at `$TACTICSIM_DB` or `~/.tacticsim/history.db`.

Docker (binds the container port to localhost only):

```bash
docker compose up --build
```

## Input format

A scenario is a JSON object. `assets`, `techniques`, `controls` and `links` are required arrays (they
may be empty); unknown extra fields are ignored. All problems are reported at once with JSON paths
such as `techniques[2].probability`. Synonyms are normalized and noted in the result.

| Field | Values / type | Meaning |
| --- | --- | --- |
| `name` | string, optional (default `Unnamed scenario`) | Display name |
| `seed` | integer, optional (default `42`) | Seed for reproducible runs |
| `runs` | integer 1..10000, optional (default `500`) | Number of Monte Carlo runs |
| `assets[].id` | non-empty string, unique | Referenced by techniques and links |
| `assets[].name` | string, optional (default `id`) | Display name |
| `assets[].exposure` | `internal` (default) / `internet`; aliases `private`, `lan`, `external`, `public` | Internet-facing assets are starting points |
| `assets[].criticality` | `low` / `medium` (default) / `high` / `critical`; aliases `info`, `moderate`, `crit` | `high` and `critical` are simulation targets |
| `techniques[].id` | string, unique | Referenced by controls |
| `techniques[].name` | string, optional | Display name |
| `techniques[].asset` | existing asset id | Asset where the step occurs |
| `techniques[].tactic` | string, optional (default `unknown`) | MITRE-style tactic label, free text |
| `techniques[].probability` | float 0..1, required | Intrinsic success probability |
| `techniques[].detection_probability` | float 0..1, required | Intrinsic chance of detection on success |
| `techniques[].time_minutes` | number >= 0, optional (default `0`) | Time added by a successful step |
| `controls[].id` | string, unique | Used by `--disable` and rankings |
| `controls[].name` | string, optional | Display name |
| `controls[].techniques` | list of technique ids, optional (default `[]`) | Coverage of the control |
| `controls[].blocks` | float 0..1, optional (default `0`) | Multiplies success down |
| `controls[].detects` | float 0..1, optional (default `0`) | Adds detection probability |
| `controls[].cost` | `low` / `medium` (default) / `high`; aliases `cheap`, `med`, `expensive` | Relative cost, shown in rankings |
| `controls[].enabled` | boolean, optional (default `true`) | Pre-disabled controls are kept but do not apply |
| `links[].source`, `links[].target` | existing asset ids | Directed edge in the attack graph |
| `links[].kind` | `network` (default) / `trust` / `credentials`; aliases `net`, `creds` | Descriptive relationship label |
| `links[].bidirectional` | boolean, optional (default `false`) | Also add the reverse edge |

See `src/tacticsim/data/sample.json` for a complete example (phishing to domain admin with six
techniques and six controls). Only the **first** technique declared for an asset is rolled during a
run; additional techniques are listed in the report with `simulated: false`. This keeps one step per
asset and makes path results easy to explain.

## Scoring model, in plain language

1. **Controls change each step.** If a technique has base success probability `p`, every covering,
   enabled control multiplies it by `(1 - blocks)`. Detection is combined the other way around:
   `d_eff = 1 - (1 - d) * product(1 - detects)`. Values are clamped to 0..1.
2. **Paths are enumerated.** Directed simple paths run from every internet-facing asset to every
   asset rated high or critical, limited to 6 assets and 1000 paths, using NetworkX.
3. **Runs are simulated.** With one `random.Random(seed)`, each run picks a path uniformly and walks
   it. A failed step stops the run; successful steps add detection chances and elapsed minutes.
   Reaching the last asset is a breach.
4. **Score and rating.** `score = breach_probability * 10` on a 0..10 scale. Ratings are:
   `none` = 0, `low` > 0, `medium` >= 4, `high` >= 7, `critical` >= 9.
   `detected_probability` is the share of all runs ending in a detected breach; `median_time_min`
   covers successful breaches only.
5. **What-if ranking.** Each enabled control is disabled in turn and the simulation is rerun with
   the same seed and run count. `breach_reduction_pp` is how many percentage points more breaches
   occur without it; `detection_increase_pp` is the drop in the share of breaches detected without
   it; `score_after` is the score in that what-if world. Sorted by breach reduction first. These are
   **simulation estimates, not guarantees** — small run counts can be noisy.

## Architecture

| Module | Responsibility |
| --- | --- |
| `src/tacticsim/__init__.py` | Package version (`0.1.0`) |
| `src/tacticsim/__main__.py` | `python -m tacticsim` entry point |
| `src/tacticsim/models.py` | Frozen dataclasses, enumerations with `.value`/`.rank`, rating thresholds |
| `src/tacticsim/normalization.py` | Synonyms, all-at-once validation, immutable models, JSON-path errors |
| `src/tacticsim/importer.py` | Input from mapping, file path or raw JSON bytes |
| `src/tacticsim/simulation.py` | Control math, NetworkX path enumeration, seeded Monte Carlo, detection stats, control ranking |
| `src/tacticsim/pipeline.py` | `analyze(...)` and the shared JSON result contract |
| `src/tacticsim/report.py` | Markdown report and escaped JSON embedding in HTML |
| `src/tacticsim/api.py` | FastAPI app factory and endpoints |
| `src/tacticsim/storage.py` | Replaceable SQLite history interface (`TACTICSIM_DB`) |
| `src/tacticsim/cli.py` | `sample`, `validate`, `analyze`, `serve` subcommands |
| `src/tacticsim/web/viewer.html` | Self-contained dark Web UI with upload, sample, filters and detail panel |
| `src/tacticsim/data/sample.json` | Realistic lab scenario |
| `rust/tacticsim/` | Optional future Rust hot path skeleton (not wired to Python) |
| `tests/` | Offline pytest suite for normalization, core, pipeline/reports/CLI and API |

## API

Interactive OpenAPI docs are served at `/docs`.

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Empty HTML app shell with upload form |
| `GET /api/health` | Liveness and version |
| `GET /api/sample` | Packaged sample scenario |
| `POST /api/analyze?runs=&seed=&disable=` | Simulate a JSON scenario; stores history; returns result with `id` |
| `GET /api/analyses` | Latest stored analyses (id, time, name, score, rating) |
| `GET /api/analyses/{id}` | Full stored result |
| `GET /api/analyses/{id}/report.html` | Self-contained HTML report |
| `GET /api/analyses/{id}/report.md` | Markdown report |
| `DELETE /api/analyses/{id}` | Remove a stored analysis |

Validation failures return HTTP 422 with `{"detail": {"errors": ["path: message", ...]}}`.

## Development

```bash
pip install -e ".[dev]"
pytest -q
ruff check .
tacticsim sample > sample.json && tacticsim analyze sample.json --json result.json -o report.html
```

The suite is offline and deterministic: fixed seeds, temporary SQLite databases and `TestClient`
only. CI runs lint, tests and a CLI smoke test on Python 3.11/3.12, plus a Docker health check.

## Roadmap

- Additional adapter formats for lab exports (scanner/adapter formats), still read-only and offline.
- PostgreSQL back end behind the small `Storage` interface.
- Optional Rust hot path for very large Monte Carlo batches.
- Richer UI: control-cost trade-off charts and saved scenario templates.

## License

MIT — see [LICENSE](LICENSE).
