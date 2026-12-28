"""Replacements for real parts, shared by several test files.

An example is an AI provider that returns prepared answers.
"""

import asyncio
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from evaluator.ai.connector import CallLimits, Connector
from evaluator.ai.types import Adapter, AIRequest, Message, ModelConfig, ProviderError, RawReply
from evaluator.budget import Budget, MoneyLimits
from evaluator.storage import RunWriter

HOSTS = ("ai.example.com",)
MODEL = ModelConfig(
    provider="fake",
    family="test",
    base_url="https://ai.example.com",
    input_price=Decimal("0.10"),
    output_price=Decimal("0.50"),
)
SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "integer"}},
    "required": ["value"],
    "additionalProperties": False,
}


class ScriptedAdapter:
    """Gives prepared replies in order. The last one is repeated."""

    def __init__(self, *replies: RawReply | ProviderError, delay: float = 0) -> None:
        self.replies = list(replies)
        self.delay = delay
        self.requests: list[AIRequest] = []

    async def complete(
        self, name: str, model: ModelConfig, request: AIRequest, max_output_tokens: int
    ) -> RawReply:
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        await asyncio.sleep(self.delay)
        if isinstance(reply, ProviderError):
            raise reply
        return reply


def ok(text: str = '{"value": 1}', tokens_in: int = 100, tokens_out: int = 20) -> RawReply:
    return RawReply(text, tokens_in, tokens_out, "complete")


def request(text: str = "Hello", schema: Mapping[str, Any] = SCHEMA) -> AIRequest:
    return AIRequest(
        system="System", messages=(Message(role="user", content=text),), output_schema=dict(schema)
    )


async def no_wait(attempt: int) -> None:
    """Don't wait between attempts in tests."""


def limits(amount: int = 1_000_000, **changes: int) -> MoneyLimits:
    values = {"per_call": amount, "per_run": amount, "per_day": amount, "per_month": amount}
    return MoneyLimits(**(values | changes))


def connector(
    storage: RunWriter,
    adapter: Adapter,
    money: MoneyLimits | None = None,
    model: ModelConfig = MODEL,
) -> Connector:
    """Build a connector whose test model has a price.

    So the budget is really used.
    """
    return Connector(
        {"m": model},
        {model.provider: adapter},
        Budget(storage, money or limits()),
        CallLimits(max_input_tokens=20_000, max_output_tokens=8_000, max_retries=2),
        enabled=True,
        allowed_hosts=HOSTS,
        wait=no_wait,
    )
