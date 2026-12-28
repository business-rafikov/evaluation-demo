"""Defines the scoring rules that a run config can choose from.

Examples are an exact match, a number with a tolerance or a rubric for
the judge. automatic.py applies the rules, except the rubric.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

HORIZONS = (1, 3, 6)
# Larger numbers could overflow in calculations.
MAX_NUMBER = 1e15

type _Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
type _Threshold = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class _Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: _Name


class ExactMatch(_Criterion):
    """The field of the answer must equal the answer key."""

    type: Literal["exact"]
    field: str

    def metrics(self) -> dict[str, bool]:
        """Return metric names.

        True means that a higher value is better.
        """
        return {}


class NumberMatch(_Criterion):
    """The number must be within a tolerance.

    relative: the tolerance is a share of the key.
    """

    type: Literal["number"]
    field: str
    tolerance: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    relative: bool = False

    def metrics(self) -> dict[str, bool]:
        """Return metric names.

        True means that a higher value is better.
        """
        return {"absolute_error": False}


class SetMatch(_Criterion):
    """Compare lists of items by some of their keys.

    An empty key needs an empty answer.
    """

    type: Literal["set"]
    field: str
    keys: Annotated[tuple[str, ...], Field(min_length=1)]
    min_f1: Annotated[float, Field(gt=0, le=1)]

    def metrics(self) -> dict[str, bool]:
        """Return metric names.

        True means that a higher value is better.
        """
        return {"precision": True, "recall": True, "f1": True}


class Forecast(_Criterion):
    """Compare monthly forecasts at 1, 3 and 6 months.

    All errors must be under the limits.
    """

    type: Literal["forecast"]
    max_wape: dict[Literal["1", "3", "6"], _Threshold]
    max_balance_error: dict[Literal["1", "3", "6"], _Threshold]

    @model_validator(mode="after")
    def _all_horizons(self) -> Self:
        for limits in (self.max_wape, self.max_balance_error):
            if len(limits) != len(HORIZONS):
                raise ValueError("limits are needed for 1, 3 and 6 months")
        return self

    def metrics(self) -> dict[str, bool]:
        """Return metric names.

        True means that a higher value is better.
        """
        names = {
            f"{series}_wape_{h}": False for series in ("incoming", "outgoing") for h in (1, 3, 6)
        }
        names |= {f"{series}_mae_6": False for series in ("incoming", "outgoing")}
        names |= {f"balance_error_{h}": False for h in HORIZONS}
        return names


class Rubric(_Criterion):
    """The judge scores the explanation on a scale from 1 to `scale`."""

    type: Literal["rubric"]
    instructions: Annotated[str, Field(min_length=1, max_length=4000)]
    scale: Annotated[int, Field(ge=2, le=10)] = 5
    min_score: Annotated[int, Field(ge=2)]

    @model_validator(mode="after")
    def _score_on_scale(self) -> Self:
        if self.min_score > self.scale:
            raise ValueError("min_score is higher than the scale")
        return self

    def metrics(self) -> dict[str, bool]:
        """Return metric names.

        True means that a higher value is better.
        """
        return {"score": True}


type Automatic = ExactMatch | NumberMatch | SetMatch | Forecast
type Criterion = Annotated[Automatic | Rubric, Field(discriminator="type")]


def is_number(value: object) -> bool:
    """Accept numbers of a sensible size.

    True and False are not numbers.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return -MAX_NUMBER <= value <= MAX_NUMBER  # False for NaN too.
