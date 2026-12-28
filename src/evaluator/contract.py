"""Defines the messages between the service and a tested system.

SystemRequest is what every tested system gets, and SystemResponse is
what it must return. The file contract/openapi.yaml is generated from
these classes.
"""

import json
import math
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

type _Tokens = Annotated[int, Field(ge=0, strict=True)]


class SystemRequest(BaseModel):
    """One case.

    It must never contain the answer key, criteria or the other system's
    answer.
    """

    model_config = ConfigDict(extra="forbid")

    case_id: Annotated[str, Field(min_length=1)]
    question: str
    data: dict[str, Any]


class Usage(BaseModel):
    """What the answer cost, as reported by the tested system."""

    model: str
    input_tokens: _Tokens
    output_tokens: _Tokens
    cost_usd: Annotated[float, Field(ge=0, le=1_000_000, allow_inf_nan=False)]

    @property
    def cost_microusd(self) -> int:
        """Cost in the unit of this service, rounded up."""
        return math.ceil(round(self.cost_usd * 1_000_000, 3))


class SystemResponse(BaseModel):
    """The answer of a tested system.

    Unknown extra fields are ignored.
    """

    answer: dict[str, Any]
    explanation: str
    usage: Usage | None = None

    @field_validator("answer")
    @classmethod
    def _standard_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        # NaN and infinity are not JSON, but some parsers accept them.
        try:
            json.dumps(value, allow_nan=False)
        except (ValueError, RecursionError):
            raise ValueError("NaN and infinity are not allowed") from None
        return value


def openapi_document() -> dict[str, Any]:
    """Build the OpenAPI description of the contract."""
    schemas: dict[str, Any] = {}
    for model in (SystemRequest, SystemResponse):
        schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        schemas.update(schema.pop("$defs", {}))
        # Docstrings have line breaks that mean nothing in the document.
        schema["description"] = " ".join(schema["description"].split())
        schemas[model.__name__] = schema

    def body(name: str) -> dict[str, Any]:
        ref = {"$ref": f"#/components/schemas/{name}"}
        return {"required": True, "content": {"application/json": {"schema": ref}}}

    response = {"description": "The answer", "content": body("SystemResponse")["content"]}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Contract for tested systems",
            "version": "1.0.0",
            "description": (
                "Generated from src/evaluator/contract.py by scripts/write_contract.py. "
                "The path is an example: the endpoint is set in the run config."
            ),
        },
        "paths": {
            "/answer": {
                "post": {
                    "operationId": "answer",
                    "summary": "Answer one case",
                    "requestBody": body("SystemRequest"),
                    "responses": {"200": response},
                }
            }
        },
        "components": {"schemas": dict(sorted(schemas.items()))},
    }
