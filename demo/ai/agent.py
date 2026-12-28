"""Solves one case with an AI model, step by step.

In each step, the model either asks for a calculation or gives the final
answer. The number of steps is limited.
"""

import json
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel

from demo.ai.prompts import MONTHS, Scenario, output_schema, system_prompt, user_prompt
from demo.ai.tools import UnknownToolError, run_tool
from demo.contract import Request, Response, Usage, scenario

MAX_STEPS = 4


class AgentError(Exception):
    """The agent has no answer. Trying again would not help."""


class ModelReply(BaseModel):
    """Answer of the internal AI endpoint."""

    output: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


type AskModel = Callable[[dict[str, Any]], Awaitable[ModelReply]]


async def solve(request: Request, ask: AskModel) -> Response:
    """Answer one case in at most MAX_STEPS steps."""
    kind = scenario(request.data)
    messages = [
        {"role": "user", "content": user_prompt(kind, request.question, request.data)},
    ]
    seen: set[tuple[str, str]] = set()
    replies: list[ModelReply] = []
    for step in range(1, MAX_STEPS + 1):
        schema = output_schema(kind, tools_left=step < MAX_STEPS)
        reply = await ask(
            {"system": system_prompt(kind), "messages": messages, "output_schema": schema}
        )
        replies.append(reply)
        action = reply.output.get("action")
        try:
            if not isinstance(action, dict):
                raise AgentError("The model gave no action")
            if action["type"] == "final":
                return Response(
                    answer=_answer(kind, action["answer"], request.data),
                    explanation=str(action["explanation"]),
                    usage=_usage(replies),
                )
            call = (str(action["name"]), str(action["argument"]))
        except (KeyError, TypeError, ValueError):
            raise AgentError("The model gave an answer in a wrong form") from None
        if call in seen:
            raise AgentError("Stopped: the model repeated the same tool call")
        seen.add(call)
        try:
            result = run_tool(*call, request.data)
        except UnknownToolError:
            raise AgentError("The model asked for an unknown calculation") from None
        messages += [
            {"role": "assistant", "content": json.dumps(reply.output)},
            {"role": "user", "content": f"Result of {call[0]}:\n{result}"},
        ]
    raise AgentError("Stopped: no answer after the last step")


def _answer(kind: Scenario, answer: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if kind == "anomalies":
        return {"anomalies": list(answer["anomalies"])}
    incoming, outgoing = _months(answer["incoming"]), _months(answer["outgoing"])
    # The balance follows from the other two, so the model doesn't have
    # to calculate it.
    balance, last = [], float(data["history"][-1]["closing"])
    for received, paid in zip(incoming, outgoing, strict=True):
        last += received - paid
        balance.append(round(last, 2))
    return {"incoming": incoming, "outgoing": outgoing, "balance": balance}


def _months(values: dict[str, Any]) -> list[float]:
    return [round(float(values[f"month_{n}"]), 2) for n in range(1, MONTHS + 1)]


def _usage(replies: list[ModelReply]) -> Usage:
    return Usage(
        model=replies[-1].model,
        input_tokens=sum(reply.input_tokens for reply in replies),
        output_tokens=sum(reply.output_tokens for reply in replies),
        cost_usd=sum(reply.cost_usd for reply in replies),
    )
