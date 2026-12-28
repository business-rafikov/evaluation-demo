"""Defines the config of one run and checks it before the first call.

The config names the two systems, the cases, the scoring criteria and
the limits. The checks find mistakes before any money is spent. Settings
of the whole service are in config.py.
"""

import os
from dataclasses import dataclass
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from evaluator.ai.connector import Connector
from evaluator.ai.types import AIServiceError
from evaluator.config import Settings
from evaluator.hosts import HostError, check_url
from evaluator.scoring.automatic import AnswerError, score_answer
from evaluator.scoring.criteria import Criterion, Rubric
from evaluator.storage import CaseSet
from evaluator.systems import Endpoint

PASSED = "passed"
DEFAULT_RATE_MID = 0.10

type _Share = Annotated[float, Field(gt=0, lt=1)]
type _Text = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\r\n|`<>]+$")]
# The prefix stops a config from sending another secret, such as the
# provider key, to a system.
type _KeyVariable = Annotated[str, Field(pattern=r"^SYSTEM_KEY_[A-Z0-9_]+$")]


class ConfigError(ValueError):
    """The run config can't be used."""


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class InternalAI(_Part):
    """The model that an AI demo system gets from this service."""

    model: str
    prompt_version: _Text


class SystemConfig(_Part):
    """One tested system."""

    name: _Text
    url: str
    api_key_env: _KeyVariable | None = None
    model_family: _Text | None = None
    internal_ai: InternalAI | None = None


class JudgeConfig(_Part):
    """A model from the models file, or an external judge."""

    model: str | None = None
    url: str | None = None
    api_key_env: _KeyVariable | None = None
    model_family: _Text | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        if (self.model is None) == (self.url is None):
            raise ValueError("set either model or url")
        return self


class RunLimits(_Part):
    """Limits of this run.

    The limits of the service can't be exceeded.
    """

    budget_usd: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0.0
    timeout_seconds: Annotated[int, Field(gt=0)] = 120
    parallel_calls: Annotated[int, Field(gt=0)] = 4


class RunConfig(_Part):
    """Everything that defines a run."""

    name: _Text
    system_a: SystemConfig
    system_b: SystemConfig
    judge: JudgeConfig | None = None
    case_set: str
    criteria: Annotated[tuple[Criterion, ...], Field(min_length=1, max_length=10)]
    primary_metric: str
    failed_value: Annotated[float, Field(allow_inf_nan=False)] | None = None
    repeats: Annotated[int, Field(gt=0)] = 3
    significance_level: _Share = 0.05
    power: Annotated[float, Field(ge=0.5, lt=1)] = 0.80
    mid: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    seed: Annotated[int, Field(ge=0)] = 1
    limits: RunLimits = RunLimits()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        names = [criterion.name for criterion in self.criteria]
        if len(set(names)) != len(names):
            raise ValueError("criteria need different names")
        if self.system_a.name == self.system_b.name:
            raise ValueError("the systems need different names")
        if self.rubrics and self.judge is None:
            raise ValueError("a rubric needs a judge")
        if self.judge and not self.rubrics:
            raise ValueError("a judge needs a rubric")
        metrics = {metric.name: metric for metric in self.metrics()}
        primary = metrics.get(self.primary_metric)
        if primary is None:
            raise ValueError(f"primary_metric must be one of: {', '.join(metrics)}")
        if self.mid is None and not primary.is_rate:
            raise ValueError("a numeric primary metric needs its own mid")
        if self.mid is not None and primary.is_rate and self.mid >= 1:
            raise ValueError("mid of a pass rate is a share: 0.1 = 10 percentage points")
        if not primary.higher_is_better and self.failed_value is None:
            raise ValueError(
                "failed_value is needed: the value of a failed case for a metric where lower is "
                "better. Choose a clearly bad value"
            )
        if primary.higher_is_better and self.failed_value is not None:
            raise ValueError("failed_value is only for a primary metric where lower is better")
        return self

    @property
    def rubrics(self) -> tuple[Rubric, ...]:
        """Criteria for the judge."""
        return tuple(item for item in self.criteria if isinstance(item, Rubric))

    @property
    def systems(self) -> dict[str, SystemConfig]:
        """Both systems by their short name."""
        return {"A": self.system_a, "B": self.system_b}

    def metrics(self) -> tuple["Metric", ...]:
        """Return all metrics that can be compared."""
        result = []
        for criterion in self.criteria:
            repeats = 1 if isinstance(criterion, Rubric) else self.repeats
            result.append(Metric(criterion, PASSED, True, repeats))
            result += [
                Metric(criterion, name, better, repeats)
                for name, better in criterion.metrics().items()
            ]
        return tuple(result)

    def primary(self) -> "Metric":
        """Return the metric that decides the verdict."""
        return next(metric for metric in self.metrics() if metric.name == self.primary_metric)


@dataclass(frozen=True)
class Metric:
    """One value per answer. The judge scores only the first repeat."""

    criterion: Criterion
    field: str
    higher_is_better: bool
    repeats: int

    @property
    def name(self) -> str:
        """Name in the config and in reports."""
        return f"{self.criterion.name}.{self.field}"

    @property
    def is_rate(self) -> bool:
        """Tell if this is a pass rate."""
        return self.field == PASSED


def endpoint(part: SystemConfig | JudgeConfig) -> Endpoint:
    """Return the address with its key from the environment."""
    key = os.environ.get(part.api_key_env) if part.api_key_env else None
    return Endpoint(part.url or "", key)


def check(config: RunConfig, settings: Settings, connector: Connector, cases: CaseSet) -> None:
    """Raise ConfigError with all problems, before any call is made."""
    problems = _limit_problems(config, settings, cases)
    for name, part in (
        ("system_a", config.system_a),
        ("system_b", config.system_b),
        ("judge", config.judge),
    ):
        if part is None:
            continue
        if part.url is not None:
            try:
                check_url(part.url, settings.allowed_hosts)
            except HostError as error:
                problems.append(f"{name}: {error}")
        if part.api_key_env and not os.environ.get(part.api_key_env):
            problems.append(f"{name}: {part.api_key_env} is not set")
    for model in sorted(set(used_models(config).values())):
        try:
            if not connector.has_key(model):
                problems.append(f"The provider key for {model} is not set")
        except AIServiceError as error:
            problems.append(str(error))
    problems += _key_problems(config, cases)
    if problems:
        raise ConfigError("; ".join(problems))


def used_models(config: RunConfig) -> dict[str, str]:
    """Models that this service calls, by role."""
    models = {
        name: system.internal_ai.model
        for name, system in config.systems.items()
        if system.internal_ai
    }
    if config.judge and config.judge.model:
        models["judge"] = config.judge.model
    return models


def _limit_problems(config: RunConfig, settings: Settings, cases: CaseSet) -> list[str]:
    values = [
        ("Cases", len(cases.cases), settings.max_cases_per_run),
        ("Repeats", config.repeats, settings.max_repeats),
        ("limits.parallel_calls", config.limits.parallel_calls, settings.max_parallel_calls),
        ("limits.timeout_seconds", config.limits.timeout_seconds, settings.system_timeout_seconds),
    ]
    return [
        f"{name}: {value} is over the limit of the service, {limit}"
        for name, value, limit in values
        if value > limit
    ]


def _key_problems(config: RunConfig, cases: CaseSet) -> list[str]:
    """Check that the answer keys pass every automatic criterion."""
    for criterion in config.criteria:
        if isinstance(criterion, Rubric):
            continue
        for case in cases.cases:
            key: dict[str, Any] = case.key.answer
            try:
                fits = score_answer(criterion, key, key).passed
            except (AnswerError, KeyError, TypeError, ValueError, ZeroDivisionError):
                fits = False
            if not fits:
                return [f"Criterion {criterion.name} doesn't fit the answer key of {case.case_id}"]
    return []
