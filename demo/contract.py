"""The HTTP contract on the side of a tested system.

It is written as an external team would do it from
contract/openapi.yaml.
"""

from typing import Any, Literal

from pydantic import BaseModel


class Request(BaseModel):
    """One case."""

    case_id: str
    question: str
    data: dict[str, Any]


class Usage(BaseModel):
    """Tokens and cost of one answer."""

    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class Response(BaseModel):
    """The answer to one case."""

    answer: dict[str, Any]
    explanation: str
    usage: Usage


def scenario(data: dict[str, Any]) -> Literal["anomalies", "forecasts"]:
    """Recognize the task from the input data."""
    if "transactions" in data:
        return "anomalies"
    if "history" in data:
        return "forecasts"
    raise ValueError("Unknown kind of case")
