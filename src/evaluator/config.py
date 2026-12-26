"""Service settings from environment variables (see .env.example)."""

from collections.abc import Mapping
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, SecretStr, ValidationError

PREFIX = "EVALUATOR_"


class SettingsError(ValueError):
    """The environment variables are not valid."""


def _split(value: object) -> object:
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    return value


type _Positive = Annotated[int, Field(gt=0)]
type _Money = Annotated[int, Field(ge=0)]


class Settings(BaseModel):
    """All limits of the service. Money is in micro-dollars: 1,000,000 = 1 USD."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runs_dir: str = "runs"
    api_keys: Annotated[tuple[SecretStr, ...], BeforeValidator(_split)] = ()
    allowed_hosts: Annotated[tuple[str, ...], BeforeValidator(_split)] = ()

    ai_enabled: bool = False
    max_input_tokens: _Positive = 20_000
    max_output_tokens: _Positive = 8_000
    max_agent_steps: _Positive = 4
    max_response_bytes: _Positive = 1_000_000
    max_cases_per_run: _Positive = 500
    max_repeats: _Positive = 5
    max_parallel_calls: _Positive = 8
    max_retries: Annotated[int, Field(ge=0)] = 2
    system_timeout_seconds: _Positive = 120
    requests_per_minute: _Positive = 60

    max_cost_per_call_microusd: _Money = 0
    max_cost_per_run_microusd: _Money = 0
    daily_budget_microusd: _Money = 0
    monthly_budget_microusd: _Money = 0


def load_settings(environ: Mapping[str, str]) -> Settings:
    """Read the settings. An unknown EVALUATOR_ variable is an error, to catch typing mistakes."""
    values = {
        name.removeprefix(PREFIX).lower(): value
        for name, value in environ.items()
        if name.startswith(PREFIX)
    }
    try:
        return Settings.model_validate(values)
    except ValidationError as error:
        # The rejected values are left out: one of them can be a secret.
        problems = "; ".join(
            f"{PREFIX}{str(item['loc'][0]).upper()}: {item['msg']}" for item in error.errors()
        )
        raise SettingsError(f"Invalid settings: {problems}") from None
