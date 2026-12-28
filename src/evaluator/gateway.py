"""Internal endpoint that gives AI answers to the AI demo system.

The demo system has no provider key, so it asks this service. A request
is accepted only while the service waits for the system's answer to a
case.

How it works: every attempt to call a system gets a random call id in a
header. The system sends the id back with its AI requests, so that each
request belongs to exactly one open call.
"""

import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict

from evaluator.ai.connector import Connector
from evaluator.ai.types import AIAnswerError, AIReply, AIRequest, AIServiceError
from evaluator.budget import BudgetExceededError

CALL_HEADER = "X-Call-Id"

type StepResult = AIReply | AIAnswerError | AIServiceError


class NotAllowedError(Exception):
    """There is no open call, or a rule of the run is broken."""


class GatewayRequest(BaseModel):
    """AI request of a demo system."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: str
    prompt_version: str
    request: AIRequest


@dataclass
class OpenCall:
    """One case that a system is working on.

    problem: this service failed, not the system.
    """

    run_id: str
    model: str
    prompt_version: str
    log: Callable[[int, StepResult], None]
    problem: Exception | None = None
    steps: int = field(default=0, init=False)
    call_id: str = field(default="", init=False)


class Gateway:
    """Connects the internal AI endpoint with the running calls."""

    def __init__(self, connector: Connector, max_steps: int) -> None:
        """Start without open calls."""
        self._connector = connector
        self._max_steps = max_steps
        self._open: dict[str, OpenCall] = {}

    @contextmanager
    def open(self, call: OpenCall) -> Iterator[Callable[[], dict[str, str]]]:
        """Allow AI calls until the block ends.

        The result is called before every attempt.
        """

        def new_attempt() -> dict[str, str]:
            if isinstance(call.problem, BudgetExceededError):
                raise call.problem  # Trying again can't help.
            self._open.pop(call.call_id, None)
            call.call_id, call.steps, call.problem = secrets.token_urlsafe(16), 0, None
            self._open[call.call_id] = call
            return {CALL_HEADER: call.call_id}

        try:
            yield new_attempt
        finally:
            self._open.pop(call.call_id, None)

    async def complete(self, message: GatewayRequest) -> AIReply:
        """Answer one AI request of a demo system."""
        call = self._open.get(message.call_id)
        if call is None:
            raise NotAllowedError("There is no open call with this id")
        if message.prompt_version != call.prompt_version:
            error = NotAllowedError(
                f"The system uses prompt version {message.prompt_version!r}, but the run config "
                f"says {call.prompt_version!r}"
            )
            call.problem = error
            raise error
        if call.steps >= self._max_steps:
            raise NotAllowedError(f"The limit of {self._max_steps} AI steps per case is reached")
        step = call.steps
        call.steps += 1
        try:
            reply = await self._connector.complete(call.run_id, call.model, message.request)
        except (AIAnswerError, AIServiceError) as error:
            if isinstance(error, AIServiceError):
                call.problem = error
            call.log(step, error)
            raise
        except BudgetExceededError as error:
            call.problem = error
            raise
        call.log(step, reply)
        return reply
