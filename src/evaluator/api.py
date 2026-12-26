"""REST API. Every request needs an API key, except the health check."""

import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from evaluator.access import KeyGuard
from evaluator.config import Settings
from evaluator.storage import ReportFormat, RunNotFoundError, RunReader, StorageError

HEALTH_PATH = "/health"
KEY_HEADER = "X-API-Key"


def create_app(
    settings: Settings, storage: RunReader, clock: Callable[[], float] = time.monotonic
) -> FastAPI:
    """Create the API for one runs folder."""
    # The automatic documentation pages would be readable without a key.
    app = FastAPI(title="Evaluator", docs_url=None, redoc_url=None, openapi_url=None)
    guard = KeyGuard(settings.api_keys, settings.requests_per_minute, clock)

    @app.middleware("http")
    async def check_key(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path != HEALTH_PATH:
            position = guard.find(request.headers.get(KEY_HEADER, ""))
            if position is None:
                return _error(401, f"Missing or wrong API key. Send it in {KEY_HEADER}.")
            if not guard.allow(position):
                return _error(429, "Too many requests. Try again in a minute.")
        return await call_next(request)

    @app.exception_handler(RunNotFoundError)
    async def not_found(request: Request, error: RunNotFoundError) -> Response:
        return _error(404, str(error))

    @app.exception_handler(StorageError)
    async def storage_failed(request: Request, error: StorageError) -> Response:
        return _error(500, str(error))

    @app.get(HEALTH_PATH)
    def health() -> dict[str, Any]:
        return {"status": "ok"}

    @app.get("/v1/runs")
    def list_runs() -> dict[str, Any]:
        return {"runs": storage.list_runs()}

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        return {"run_id": run_id, **storage.read_manifest(run_id).model_dump(mode="json")}

    @app.get("/v1/runs/{run_id}/report")
    def get_report(
        run_id: str, report_format: Annotated[ReportFormat, Query(alias="format")] = "json"
    ) -> Response:
        text = storage.read_report(run_id, report_format)
        if report_format == "json":
            return Response(text, media_type="application/json")
        return PlainTextResponse(text, media_type="text/markdown")

    return app


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)
