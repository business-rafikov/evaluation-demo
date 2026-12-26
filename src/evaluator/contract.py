"""The HTTP contract that every tested system follows."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

type _Tokens = Annotated[int, Field(ge=0, strict=True)]


class SystemRequest(BaseModel):
    """One case. It must never contain the answer key, criteria or the other system's answer."""

    model_config = ConfigDict(extra="forbid")

    case_id: Annotated[str, Field(min_length=1)]
    question: str
    data: dict[str, Any]


class Usage(BaseModel):
    """What the answer cost, as reported by the tested system."""

    model: str
    input_tokens: _Tokens
    output_tokens: _Tokens
    cost_usd: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class SystemResponse(BaseModel):
    """The answer of a tested system. Unknown extra fields are ignored."""

    answer: dict[str, Any]
    explanation: str
    usage: Usage | None = None


def openapi_document() -> dict[str, Any]:
    """Build the OpenAPI description of the contract."""
    schemas: dict[str, Any] = {}
    for model in (SystemRequest, SystemResponse):
        schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        schemas.update(schema.pop("$defs", {}))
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
