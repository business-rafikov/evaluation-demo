"""Defines the lines that are saved in the files of a run.

There is one class for each kind: the run itself, a call, a score and a
cost. The formats are described in claude/main/storage.md.
"""

from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

type SystemName = Literal["A", "B"]
type _Count = Annotated[int, Field(ge=0)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class RunManifest(_Record):
    """Everything needed to reproduce a run.

    settings: model settings and technical limits.
    """

    created_at: AwareDatetime
    seed: _Count
    case_set_hash: str
    prompt_versions: dict[str, str]
    models: dict[str, str]
    settings: dict[str, Any] = {}
    fake_ai: bool = False
    config: dict[str, Any]


class CallRecord(_Record):
    """One finished call, successful or failed after all retries."""

    kind: Literal["system", "ai", "judge"]
    system: SystemName
    case_id: str
    repeat: _Count
    step: _Count = 0
    status: Literal["ok", "failed"]
    fault: Literal["system", "service"] | None = None
    attempts: Annotated[int, Field(ge=1)]
    started_at: AwareDatetime
    duration_ms: _Count
    model: str | None = None
    input_tokens: _Count | None = None
    output_tokens: _Count | None = None
    cost_microusd: _Count | None = None
    response: dict[str, Any] | None = None
    error: str | None = None


class ScoreRecord(_Record):
    """The scores that one criterion gives to one answer.

    metrics is empty if the answer can't be scored. passed is None
    without a threshold.
    """

    source: Literal["automatic", "judge"]
    criterion: str
    system: SystemName
    case_id: str
    repeat: _Count
    metrics: dict[str, float]
    passed: bool | None = None
    error: str | None = None


class CostRecord(_Record):
    """A reservation before an AI call, or the real cost after it."""

    type: Literal["reserved", "real"]
    reservation_id: str
    run_id: str
    at: AwareDatetime
    amount_microusd: _Count
