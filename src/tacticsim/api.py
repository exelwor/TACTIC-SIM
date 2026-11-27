"""FastAPI layer: thin endpoints over the pipeline, reports and storage."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse

from tacticsim import __version__
from tacticsim.importer import ScenarioValidationError
from tacticsim.pipeline import analyze as run_analysis
from tacticsim.report import render_html, render_markdown
from tacticsim.storage import Storage

SAMPLE_PATH = Path(__file__).resolve().parent / "data" / "sample.json"


def create_app(db_path: str | None = None) -> FastAPI:
    """Create the app with its own storage instance (no global state)."""
    storage = Storage(db_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        storage.init()
        yield

    app = FastAPI(
        title="TACTIC SIM",
        version=__version__,
        description="Offline red team / blue team scenario simulation with what-if control ranking.",
        lifespan=lifespan,
    )

    def _result_or_404(analysis_id: int) -> dict[str, Any]:
        result = storage.get(analysis_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Analysis not found")
        return result

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index() -> str:
        return render_html(None)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "tool": "tactic-sim", "version": __version__}

    @app.get("/api/sample")
    async def sample() -> dict[str, Any]:
        return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))

    @app.post("/api/analyze")
    async def analyze(
        request: Request,
        runs: int | None = Query(None, ge=1, le=10000),
        seed: int | None = Query(None),
        disable: str | None = Query(None, description="Comma-separated control ids"),
    ) -> dict[str, Any]:
        raw = await request.body()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=422,
                detail={"errors": [f"$: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]},
            ) from None
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail={"errors": [f"$: invalid UTF-8: {exc.reason}"]}) from None
        try:
            result = run_analysis(payload, runs=runs, seed=seed, disable=disable or ())
        except ScenarioValidationError as exc:
            raise HTTPException(status_code=422, detail={"errors": exc.errors}) from None
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"errors": [f"query: {exc}"]}) from None
        result["id"] = storage.save(result)
        return result

    @app.get("/api/analyses")
    async def analyses(limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
        return storage.list(limit)

    @app.get("/api/analyses/{analysis_id}")
    async def analysis(analysis_id: int) -> dict[str, Any]:
        return _result_or_404(analysis_id)

    @app.get("/api/analyses/{analysis_id}/report.html", response_class=HTMLResponse)
    async def analysis_html(analysis_id: int) -> str:
        return render_html(_result_or_404(analysis_id))

    @app.get("/api/analyses/{analysis_id}/report.md")
    async def analysis_markdown(analysis_id: int) -> PlainTextResponse:
        return PlainTextResponse(render_markdown(_result_or_404(analysis_id)), media_type="text/markdown")

    @app.delete("/api/analyses/{analysis_id}")
    async def delete_analysis(analysis_id: int) -> dict[str, Any]:
        if not storage.delete(analysis_id):
            raise HTTPException(status_code=404, detail="Analysis not found")
        return {"deleted": True, "id": analysis_id}

    return app


app = create_app()
