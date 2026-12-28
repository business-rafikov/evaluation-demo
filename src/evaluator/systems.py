"""Sends HTTP requests to tested systems and external judges.

It checks the host, limits time and size, tries again after a failure
and checks that the response has the right form.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass

import httpx2
from pydantic import BaseModel, ValidationError

from evaluator.ai.connector import backoff
from evaluator.hosts import check_url


class CallFailedError(Exception):
    """No valid response after all allowed attempts."""

    def __init__(self, message: str, attempts: int, duration_ms: int) -> None:
        """Describe the last attempt."""
        super().__init__(message)
        self.attempts = attempts
        self.duration_ms = duration_ms


@dataclass(frozen=True)
class Posted[T]:
    """A valid response. duration_ms is the time of the last attempt."""

    value: T
    attempts: int
    duration_ms: int


@dataclass(frozen=True)
class Endpoint:
    """Address and optional key of an external service."""

    url: str
    api_key: str | None = None


class _AttemptError(Exception):
    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class JsonClient:
    """Sends JSON to allowed hosts only, without following redirects."""

    def __init__(
        self,
        http: httpx2.AsyncClient,
        allowed_hosts: Collection[str],
        *,
        max_response_bytes: int,
        max_retries: int,
        wait: Callable[[int], Awaitable[None]] = backoff,
    ) -> None:
        """Use a shared HTTP client and the limits of the service."""
        self._http = http
        self._allowed_hosts = allowed_hosts
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries
        self._wait = wait

    async def post[T: BaseModel](
        self,
        endpoint: Endpoint,
        body: BaseModel,
        response_model: type[T],
        timeout_seconds: float,
        headers_for_attempt: Callable[[], dict[str, str]] = dict,
    ) -> Posted[T]:
        """Send the body until there is a valid response.

        Raise CallFailedError after all allowed attempts.
        """
        check_url(endpoint.url, self._allowed_hosts)
        attempt = 0
        while True:
            attempt += 1
            extra = headers_for_attempt()
            start = time.perf_counter()
            try:
                async with asyncio.timeout(timeout_seconds):
                    content = await self._send(endpoint, body.model_dump_json(), extra)
                return Posted(
                    response_model.model_validate_json(content), attempt, _milliseconds(start)
                )
            except TimeoutError:
                problem = f"No answer within {timeout_seconds:g} seconds"
                retryable = True
            except ValidationError as error:
                first = error.errors(include_input=False, include_url=False)[0]
                place = ".".join(str(part) for part in first["loc"])
                problem, retryable = f"Invalid response: {place or 'body'}: {first['msg']}", True
            except httpx2.HTTPError as error:
                problem, retryable = f"Connection failed: {type(error).__name__}", True
            except _AttemptError as error:
                problem, retryable = str(error), error.retryable
            if not retryable or attempt > self._max_retries:
                raise CallFailedError(problem, attempt, _milliseconds(start))
            await self._wait(attempt)

    async def _send(self, endpoint: Endpoint, body: str, extra: dict[str, str]) -> bytes:
        headers = {"Content-Type": "application/json", **extra}
        if endpoint.api_key:
            headers["Authorization"] = f"Bearer {endpoint.api_key}"
        async with self._http.stream(
            "POST", endpoint.url, content=body, headers=headers, follow_redirects=False
        ) as response:
            if response.status_code != 200:
                status = response.status_code
                raise _AttemptError(
                    f"Status {status}", retryable=status in (408, 429) or status >= 500
                )
            content = b""
            async for part in response.aiter_bytes():
                content += part
                if len(content) > self._max_response_bytes:
                    raise _AttemptError("The response is too large", retryable=False)
            return content


def _milliseconds(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)
