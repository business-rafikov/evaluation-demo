"""Defines requests, replies and errors of AI calls.

They are the same for all providers, so that other code doesn't depend
on one provider.
"""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue

type Effort = Literal["low", "medium", "high", "xhigh", "max"]
type Finish = Literal["complete", "refused", "too_long", "invalid"]
type _Price = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class ModelConfig(BaseModel):
    """One model from config/models.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Literal["anthropic", "openai_compatible", "fake"]
    family: str
    base_url: str = ""
    api_key_env: str = ""
    input_price: _Price
    output_price: _Price
    effort: Effort | None = None

    def cost_microusd(self, input_tokens: int, output_tokens: int) -> int:
        """Cost, rounded up.

        USD per million tokens equals micro-dollars per token.
        """
        return math.ceil(input_tokens * self.input_price + output_tokens * self.output_price)


FAKE_MODEL = ModelConfig(
    provider="fake", family="fake", input_price=Decimal(0), output_price=Decimal(0)
)


class Message(BaseModel):
    """One message of a conversation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["user", "assistant"]
    content: Annotated[str, Field(min_length=1)]


class AIRequest(BaseModel):
    """A question to a model.

    The answer is always JSON that follows the schema.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str
    messages: Annotated[tuple[Message, ...], Field(min_length=1)]
    output_schema: dict[str, JsonValue]


@dataclass(frozen=True)
class RawReply:
    """Reply of a provider before validation."""

    text: str
    input_tokens: int
    output_tokens: int
    finish: Finish


@dataclass(frozen=True)
class Spent:
    """Tokens and cost of all attempts of one call."""

    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_microusd: int = 0


@dataclass(frozen=True)
class AIReply:
    """A valid reply."""

    output: dict[str, Any]
    model: str
    spent: Spent


class ProviderError(Exception):
    """The provider did not answer.

    charged: False only if the provider certainly didn't process the
    request.
    """

    def __init__(self, message: str, *, retryable: bool, charged: bool) -> None:
        """Describe one failed attempt."""
        super().__init__(message)
        self.retryable = retryable
        self.charged = charged


class AIError(Exception):
    """An AI call failed after all allowed attempts."""

    def __init__(self, message: str, spent: Spent = Spent()) -> None:
        """Describe the failure and what it cost."""
        super().__init__(message)
        self.spent = spent


class AIServiceError(AIError):
    """The provider or this service failed.

    The model is not to blame.
    """


class AIAnswerError(AIError):
    """The model refused, or its answer or the request was unusable."""


class Adapter(Protocol):
    """One provider."""

    async def complete(
        self, name: str, model: ModelConfig, request: AIRequest, max_output_tokens: int
    ) -> RawReply:
        """Send one request, without retries."""
        ...
