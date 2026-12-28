"""Web server of the AI demo system.

It gets a case over HTTP, lets agent.py solve it and returns the answer.
It has no provider key and no way to the internet, so it gets AI answers
from the evaluation service.
"""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Annotated, Any

import httpx2
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from demo.ai.agent import AgentError, ModelReply, solve
from demo.ai.prompts import PROMPT_VERSION
from demo.contract import Request, Response

# Longer than the provider timeout of the evaluation service.
TIMEOUT_SECONDS = 330.0


class GatewayError(Exception):
    """The evaluation service gave no AI answer.

    The status is passed on.
    """

    def __init__(self, status: int) -> None:
        """Keep the status for the answer to the evaluation service."""
        super().__init__(f"The evaluation service gave no AI answer: status {status}")
        self.status = status


def create_app(
    environ: Mapping[str, str] = os.environ, transport: httpx2.AsyncBaseTransport | None = None
) -> FastAPI:
    """Create the service. transport: replaces the network in tests."""
    url, key = environ["AI_GATEWAY_URL"], environ["AI_GATEWAY_KEY"]
    clients: list[httpx2.AsyncClient] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx2.AsyncClient(
            transport=transport, timeout=TIMEOUT_SECONDS, trust_env=False
        ) as http:
            clients.append(http)
            yield
        clients.clear()

    app = FastAPI(
        title="AI system", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/answer", response_model=Response)
    async def answer(
        request: Request, x_call_id: Annotated[str, Header()] = ""
    ) -> Response | JSONResponse:
        async def ask(message: dict[str, Any]) -> ModelReply:
            body = {"call_id": x_call_id, "prompt_version": PROMPT_VERSION, "request": message}
            try:
                reply = await clients[0].post(url, json=body, headers={"X-Internal-Key": key})
            except httpx2.HTTPError:
                raise GatewayError(503) from None
            if reply.status_code != 200:
                raise GatewayError(reply.status_code)
            try:
                return ModelReply.model_validate_json(reply.content)
            except ValidationError:
                raise GatewayError(502) from None

        try:
            return await solve(request, ask)
        except AgentError as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        except GatewayError as error:
            return JSONResponse({"error": str(error)}, status_code=error.status)

    return app
