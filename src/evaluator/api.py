"""REST API that lets other programs control the service.

They can start, pause and resume runs, and read reports and logs. Every
request needs an API key, except the health check.
"""

import hmac
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, SecretStr

from evaluator.access import KeyGuard
from evaluator.ai.types import AIAnswerError, AIServiceError
from evaluator.budget import BudgetExceededError
from evaluator.config import Settings
from evaluator.engine import EngineError, plan_as_dict
from evaluator.gateway import GatewayRequest, NotAllowedError
from evaluator.labels import LabelError
from evaluator.run_config import ConfigError, RunConfig
from evaluator.service import Service, open_service
from evaluator.storage import (
    ReportFormat,
    ResumeError,
    RunNotFoundError,
    RunWriter,
    StorageError,
)

HEALTH_PATH = "/health"
KEY_HEADER = "X-API-Key"
INTERNAL_AI_PATH = "/internal/ai"
INTERNAL_KEY_HEADER = "X-Internal-Key"
MAX_LOG_LINES = 1_000

# The first matching type decides. The message of these errors is safe
# to show.
ERROR_STATUS: tuple[tuple[type[Exception], int], ...] = (
    (RunNotFoundError, 404),
    (ResumeError, 409),
    (StorageError, 500),
    (EngineError, 409),
    (ConfigError, 422),
    (LabelError, 422),
    (NotAllowedError, 409),
    (AIAnswerError, 422),
    (AIServiceError, 503),
    (BudgetExceededError, 402),
)


class LabelFile(BaseModel):
    """Content of the filled label file."""

    model_config = ConfigDict(extra="forbid")

    csv: str


def create_app(
    settings: Settings,
    storage: RunWriter,
    clock: Callable[[], float] = time.monotonic,
    open_parts: Callable[[], AbstractAsyncContextManager[Service]] | None = None,
) -> FastAPI:
    """Create the API for one runs folder."""
    parts: list[Service] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        opened = open_parts() if open_parts else open_service(settings, storage)
        async with opened as service:
            parts.append(service)
            yield
        parts.clear()

    # The automatic documentation pages would be readable without a key.
    app = FastAPI(
        title="Evaluator", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    # The command-line tool on this machine uses its own key, which
    # exists only in the runs folder.
    keys = (*settings.api_keys, SecretStr(storage.create_local_key()))
    guard = KeyGuard(keys, settings.requests_per_minute, clock)

    @app.middleware("http")
    async def check_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if path == INTERNAL_AI_PATH:
            if not _is_internal(settings, request):
                return _error(401, "Missing or wrong internal key")
        elif path != HEALTH_PATH:
            position = guard.find(request.headers.get(KEY_HEADER, ""))
            if position is None:
                return _error(401, f"Missing or wrong API key. Send it in {KEY_HEADER}.")
            if not guard.allow(position):
                return _error(429, "Too many requests. Try again in a minute.")
        if request.method != "GET":
            length = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or not (length or "0").isdecimal():
                return _error(411, "Send the size of the request in Content-Length")
            if int(length or "0") > settings.max_request_bytes:
                return _error(413, "The request is too large")
        return await call_next(request)

    def handler(status: int) -> Callable[[Request, Exception], Awaitable[Response]]:
        async def handle(request: Request, error: Exception) -> Response:
            return _error(status, str(error))

        return handle

    for error_type, status in ERROR_STATUS:
        app.add_exception_handler(error_type, handler(status))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> Response:
        # The rejected values are left out: one of them can be a secret
        # in the wrong place.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'][1:]) or 'config'}: {item['msg']}"
            for item in error.errors()
        )
        return _error(422, problems)

    @app.get(HEALTH_PATH)
    def health() -> dict[str, Any]:
        return {"status": "ok"}

    @app.get("/v1/runs")
    def list_runs() -> dict[str, Any]:
        return {"runs": storage.list_runs()}

    @app.post("/v1/runs/plan")
    async def plan_run(config: RunConfig) -> dict[str, Any]:
        return plan_as_dict(parts[0].engine.plan(config))

    @app.post("/v1/runs", status_code=202)
    async def start_run(config: RunConfig) -> dict[str, Any]:
        return {"run_id": parts[0].engine.start(config)}

    @app.get("/v1/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        manifest = storage.read_manifest(run_id).model_dump(mode="json")
        return {"run_id": run_id, **parts[0].engine.status(run_id), **manifest}

    @app.post("/v1/runs/{run_id}/pause", status_code=202)
    async def pause_run(run_id: str) -> dict[str, Any]:
        parts[0].engine.pause(run_id)
        return {"run_id": run_id}

    @app.post("/v1/runs/{run_id}/resume", status_code=202)
    async def resume_run(run_id: str) -> dict[str, Any]:
        parts[0].engine.resume(run_id)
        return {"run_id": run_id}

    @app.get("/v1/runs/{run_id}/report")
    def get_report(
        run_id: str, report_format: Annotated[ReportFormat, Query(alias="format")] = "json"
    ) -> Response:
        text = storage.read_report(run_id, report_format)
        if report_format == "json":
            return Response(text, media_type="application/json")
        return PlainTextResponse(text, media_type="text/markdown")

    @app.get("/v1/runs/{run_id}/calls")
    def get_calls(
        run_id: str,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=MAX_LOG_LINES)] = 100,
    ) -> dict[str, Any]:
        calls = storage.read_calls(run_id)
        page = calls[offset : offset + limit]
        return {"total": len(calls), "calls": [call.model_dump(mode="json") for call in page]}

    @app.post("/v1/runs/{run_id}/labels")
    async def create_labels(
        run_id: str, answers: Annotated[int, Query(ge=1, le=1_000)] = 60
    ) -> Response:
        text = parts[0].engine.create_labels(run_id, answers)
        return PlainTextResponse(text, media_type="text/csv")

    @app.put("/v1/runs/{run_id}/labels")
    async def import_labels(run_id: str, file: LabelFile) -> dict[str, Any]:
        return {"labels": await parts[0].engine.import_labels(run_id, file.csv)}

    @app.post(INTERNAL_AI_PATH)
    async def internal_ai(message: GatewayRequest) -> dict[str, Any]:
        reply = await parts[0].gateway.complete(message)
        return {
            "output": reply.output,
            "model": reply.model,
            "input_tokens": reply.spent.input_tokens,
            "output_tokens": reply.spent.output_tokens,
            "cost_usd": reply.spent.cost_microusd / 1_000_000,
        }

    return app


def _is_internal(settings: Settings, request: Request) -> bool:
    expected = settings.internal_key.get_secret_value() if settings.internal_key else ""
    given = request.headers.get(INTERNAL_KEY_HEADER, "")
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)
