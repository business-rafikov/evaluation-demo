"""The one way to call an AI model from this service.

The judge and the internal AI endpoint both use it. It checks the size
of the request, reserves the cost, calls the provider, tries again after
a failure and checks the answer. If AI calls are switched off, it uses
the fake provider.
"""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from evaluator.ai.types import (
    FAKE_MODEL,
    Adapter,
    AIAnswerError,
    AIReply,
    AIRequest,
    AIServiceError,
    ModelConfig,
    ProviderError,
    Spent,
)
from evaluator.budget import Budget
from evaluator.hosts import HostError, check_url
from evaluator.storage import StorageError, read_yaml

logger = logging.getLogger("evaluator.ai")

# Tokens that a provider can add to the request, for example for the
# answer schema.
INPUT_OVERHEAD = 1_000


@dataclass(frozen=True)
class CallLimits:
    """Technical limits of one AI call."""

    max_input_tokens: int
    max_output_tokens: int
    max_retries: int


def load_models(path: Path) -> dict[str, ModelConfig]:
    """Read config/models.yaml."""
    content = read_yaml(path)
    try:
        return TypeAdapter(dict[str, ModelConfig]).validate_python(content["models"])
    except (ValidationError, KeyError, TypeError) as error:
        raise StorageError(f"{path} is not valid: {error}") from None


def max_input_tokens(request: AIRequest) -> int:
    """Upper limit for the input tokens.

    A token is never shorter than one byte.
    """
    return len(request.model_dump_json().encode()) + INPUT_OVERHEAD


async def backoff(attempt: int) -> None:
    """Wait 1, 2, 4... seconds before the next attempt, at most 30."""
    await asyncio.sleep(min(2.0 ** (attempt - 1), 30))


class Connector:
    """Calls models.

    With enabled=False, every model is replaced by the free fake one.
    """

    def __init__(
        self,
        models: Mapping[str, ModelConfig],
        adapters: Mapping[str, Adapter],
        budget: Budget,
        limits: CallLimits,
        *,
        enabled: bool,
        allowed_hosts: Collection[str],
        wait: Callable[[int], Awaitable[None]] = backoff,
    ) -> None:
        """Connect the models with their adapters and the budget."""
        self._models = models
        self._adapters = adapters
        self._budget = budget
        self._limits = limits
        self._wait = wait
        self._allowed_hosts = allowed_hosts
        self.enabled = enabled

    def model(self, name: str) -> ModelConfig:
        """Return the model that is really used."""
        if name not in self._models:
            raise AIServiceError(f"Model {name} is not in the models file")
        return self._models[name] if self.enabled else FAKE_MODEL

    def configured(self, name: str) -> ModelConfig:
        """Return the configured model, also when AI calls are off."""
        self.model(name)
        return self._models[name]

    def has_key(self, name: str) -> bool:
        """Tell if the provider key is available, or not needed."""
        model = self.model(name)
        return model.provider == "fake" or bool(os.environ.get(model.api_key_env))

    def max_cost(self, name: str) -> int:
        """Highest possible cost of one attempt with the real model."""
        limits = self._limits
        return self.configured(name).cost_microusd(
            limits.max_input_tokens, limits.max_output_tokens
        )

    async def complete(self, run_id: str, name: str, request: AIRequest) -> AIReply:
        """Return a valid answer.

        BudgetExceededError passes through, so that the run pauses.
        """
        model = self.model(name)
        if model.provider != "fake":
            try:
                check_url(model.base_url, self._allowed_hosts)
            except HostError as error:
                raise AIServiceError(str(error)) from None
        tokens = max_input_tokens(request)
        if tokens > self._limits.max_input_tokens:
            raise AIAnswerError(
                f"The request can have {tokens} tokens. "
                f"The limit is {self._limits.max_input_tokens}."
            )
        maximum = model.cost_microusd(tokens, self._limits.max_output_tokens)
        spent = Spent()
        for attempt in range(1, self._limits.max_retries + 2):
            last = attempt == self._limits.max_retries + 1
            reservation = self._budget.reserve(run_id, maximum)
            try:
                reply = await self._adapters[model.provider].complete(
                    name, model, request, self._limits.max_output_tokens
                )
            except ProviderError as error:
                charged = maximum if error.charged else 0
                if not error.charged:
                    self._budget.settle(reservation, 0)
                spent = _add(spent, 0, 0, charged)
                logger.warning("AI call failed: run=%s model=%s %s", run_id, name, error)
                if last or not error.retryable:
                    raise AIServiceError(str(error), spent) from None
                await self._wait(attempt)
                continue
            cost = model.cost_microusd(reply.input_tokens, reply.output_tokens)
            self._budget.settle(reservation, cost)
            spent = _add(spent, reply.input_tokens, reply.output_tokens, cost)
            if cost > maximum:
                logger.error("AI call cost %d, more than the reserved %d", cost, maximum)
            if reply.finish == "refused":
                raise AIAnswerError("The model refused to answer", spent)
            output = _parse(reply.text) if reply.finish == "complete" else None
            if output is not None:
                return AIReply(output, name if self.enabled else "fake", spent)
            if last:
                raise AIAnswerError(f"The model gave no usable answer ({reply.finish})", spent)
        raise AssertionError("unreachable")


def _add(spent: Spent, input_tokens: int, output_tokens: int, cost: int) -> Spent:
    return Spent(
        spent.attempts + 1,
        spent.input_tokens + input_tokens,
        spent.output_tokens + output_tokens,
        spent.cost_microusd + cost,
    )


def _parse(text: str) -> dict[str, object] | None:
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None
