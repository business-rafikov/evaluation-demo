"""Fake AI provider for tests and the free demo.

It returns answers with a valid form but no meaning. It costs nothing
and needs no key.
"""

import hashlib
import random
from typing import Any

from evaluator.ai.types import AIRequest, ModelConfig, RawReply
from evaluator.jsontext import to_json


class FakeAdapter:
    """Fills the answer schema with values made from the request."""

    async def complete(
        self, name: str, model: ModelConfig, request: AIRequest, max_output_tokens: int
    ) -> RawReply:
        """Return a repeatable answer."""
        text = request.model_dump_json()
        seed = hashlib.sha256(text.encode()).digest()
        rng = random.Random(seed)  # noqa: S311 - not for security
        reply = to_json(_fill(request.output_schema, rng))
        return RawReply(reply, len(text) // 4, len(reply) // 4 + 1, "complete")


def _fill(schema: Any, rng: random.Random) -> Any:
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return rng.choice(schema["enum"])
    if "anyOf" in schema:
        # By convention, our schemas put the final answer last. This
        # ends an agent loop.
        return _fill(schema["anyOf"][-1], rng)
    match schema.get("type"):
        case "object":
            return {key: _fill(value, rng) for key, value in schema.get("properties", {}).items()}
        case "array":
            return []
        case "integer" | "number":
            return rng.randint(0, 100)
        case "boolean":
            return rng.random() < 0.5
        case _:
            return "Fake AI answer"
