"""Web server of a fake system that is sometimes wrong on purpose.

The share of correct answers is a setting, for example 70%. It has no
access to answer keys. It can be right because the task is trivial: data
= {"numbers": [1, 2, 3]}, correct answer = {"sum": 6}.
"""

import hashlib
import os
import random
from collections import Counter
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

type _Share = Annotated[float, Field(ge=0, le=1)]
PREFIX = "FAKE_"


class FakeConfig(BaseModel):
    """Behaviour of the fake system.

    accuracy: expected share of correct answers.
    seed: two systems with the same seed find the same cases difficult.
    repeat_noise: share of calls decided again by chance. 0 = every
    repeat gives the same answer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accuracy: _Share = 0.8
    seed: int = 1
    repeat_noise: _Share = 0.0


class FakeData(BaseModel):
    """Input data of the trivial task."""

    numbers: list[int]


class FakeRequest(BaseModel):
    """Request in the format of the contract."""

    case_id: str
    question: str
    data: FakeData


class FakeSystem:
    """Decides for every call if the answer is correct."""

    def __init__(self, config: FakeConfig) -> None:
        """Start with no calls."""
        self._config = config
        self._calls: Counter[str] = Counter()

    def is_correct(self, case_id: str) -> bool:
        """Decide the next call of this case.

        Repeatable from the seed and the call order.
        """
        call = self._calls[case_id]
        self._calls[case_id] += 1
        difficulty = self._random(case_id, "case")
        if self._random(case_id, f"noise-{call}") < self._config.repeat_noise:
            difficulty = self._random(case_id, f"repeat-{call}")
        return difficulty < self._config.accuracy

    def answer(self, request: FakeRequest) -> dict[str, Any]:
        """Return a response in the format of the contract."""
        total = sum(request.data.numbers)
        if not self.is_correct(request.case_id):
            total += 1
        return {
            "answer": {"sum": total},
            "explanation": f"The sum of the numbers is {total}.",
            "usage": {"model": "fake", "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
        }

    def _random(self, case_id: str, purpose: str) -> float:
        key = f"{self._config.seed}|{purpose}|{case_id}".encode()
        seed = hashlib.sha256(key).digest()
        return random.Random(seed).random()  # noqa: S311 - not security


def config_from_environment(environ: Mapping[str, str]) -> FakeConfig:
    """Read the FAKE_ variables."""
    values = {
        name.removeprefix(PREFIX).lower(): value
        for name, value in environ.items()
        if name.startswith(PREFIX)
    }
    return FakeConfig.model_validate(values)


def create_app() -> FastAPI:
    """Create the fake system from the environment."""
    system = FakeSystem(config_from_environment(os.environ))
    app = FastAPI(title="Fake system", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/answer")
    async def answer(request: FakeRequest) -> dict[str, Any]:
        return system.answer(request)

    return app
