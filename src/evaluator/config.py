"""Settings of the whole service, read from environment variables.

Examples are keys, allowed hosts and money limits. They are listed in
.env.example. The settings of a single run are in run_config.py.
"""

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
    """All limits of the service.

    Money is in micro-dollars: 1,000,000 = 1 USD.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Folders and files
    runs_dir: str = "runs"
    dataset_dir: str = "dataset"
    evaluation_dir: str = "evaluation"
    models_file: str = "config/models.yaml"
    api_keys: Annotated[tuple[SecretStr, ...], BeforeValidator(_split)] = ()
    allowed_hosts: Annotated[tuple[str, ...], BeforeValidator(_split)] = ()

    internal_key: SecretStr | None = None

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
    max_request_bytes: _Positive = 2_000_000

    max_cost_per_call_microusd: _Money = 0
    max_cost_per_run_microusd: _Money = 0
    daily_budget_microusd: _Money = 0
    monthly_budget_microusd: _Money = 0


# Settings of the installation, not of the user. They are not in
# .env.example.
PATH_SETTINGS = {"runs_dir", "dataset_dir", "evaluation_dir", "models_file"}
# Published in this repository, so it must not protect real money.
DEMO_INTERNAL_KEY = "demo-internal-key"


def load_settings(environ: Mapping[str, str]) -> Settings:
    """Read the settings.

    An unknown EVALUATOR_ variable is an error, to catch typing
    mistakes.
    """
    values = {
        name.removeprefix(PREFIX).lower(): value
        for name, value in environ.items()
        if name.startswith(PREFIX)
    }
    try:
        settings = Settings.model_validate(values)
    except ValidationError as error:
        # The rejected values are left out: one of them can be a secret.
        problems = "; ".join(
            f"{PREFIX}{str(item['loc'][0]).upper()}: {item['msg']}" for item in error.errors()
        )
        raise SettingsError(f"Invalid settings: {problems}") from None
    internal = settings.internal_key.get_secret_value() if settings.internal_key else ""
    if settings.ai_enabled and internal in ("", DEMO_INTERNAL_KEY):
        raise SettingsError(f"Set your own {PREFIX}INTERNAL_KEY before turning on real AI calls")
    return settings
