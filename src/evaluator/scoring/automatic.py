"""Compares an answer with the answer key and calculates its score.

It decides if the case passed and calculates metrics such as F1 or the
forecast error. No AI is used.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from evaluator.scoring.criteria import (
    HORIZONS,
    Automatic,
    ExactMatch,
    Forecast,
    NumberMatch,
    SetMatch,
    is_number,
)

MONTHS = max(HORIZONS)
MAX_ITEMS = 1_000


class AnswerError(ValueError):
    """The answer of a tested system doesn't have the requested form."""


@dataclass(frozen=True)
class Score:
    """Metrics of one answer and whether it passed."""

    metrics: dict[str, float]
    passed: bool


def score_answer(criterion: Automatic, answer: dict[str, Any], key: dict[str, Any]) -> Score:
    """Score one answer. Raise AnswerError if it can't be scored."""
    match criterion:
        case ExactMatch():
            value, expected = _field(answer, criterion.field), key[criterion.field]
            # In Python True == 1, but in an answer they are different.
            return Score({}, type(value) is type(expected) and value == expected)
        case NumberMatch():
            return _number(criterion, _field(answer, criterion.field), key[criterion.field])
        case SetMatch():
            return _set(criterion, _field(answer, criterion.field), key[criterion.field])
        case Forecast():
            return _forecast(criterion, answer, key)


def _field(answer: dict[str, Any], name: str) -> Any:
    if name not in answer:
        raise AnswerError(f"The answer has no field {name!r}")
    return answer[name]


def _number(criterion: NumberMatch, value: Any, expected: float) -> Score:
    if not is_number(value):
        raise AnswerError(f"The field {criterion.field!r} is not a number")
    error = abs(value - expected)
    limit = criterion.tolerance * (abs(expected) if criterion.relative else 1)
    # A small addition, so that rounding inside the computer doesn't
    # decide.
    return Score({"absolute_error": float(error)}, error <= limit + 1e-9 * max(1, abs(expected)))


def _set(criterion: SetMatch, value: Any, expected: list[dict[str, Any]]) -> Score:
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise AnswerError(f"The field {criterion.field!r} is not a list of at most {MAX_ITEMS}")
    reported = set()
    for item in value:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(name), str) for name in criterion.keys
        ):
            raise AnswerError(f"Every item needs the text fields {', '.join(criterion.keys)}")
        reported.add(tuple(item[name] for name in criterion.keys))
    correct = {tuple(item[name] for name in criterion.keys) for item in expected}

    found = len(reported & correct)
    counts = {
        "found": float(found),
        "false_alarms": float(len(reported - correct)),
        "missed": float(len(correct - reported)),
    }
    if not correct:
        # Precision and recall are not defined for a clean case.
        return Score(counts, not reported)
    precision = found / len(reported) if reported else 0.0
    recall = found / len(correct)
    f1 = 2 * found / (len(reported) + len(correct))
    metrics = {"precision": precision, "recall": recall, "f1": f1, **counts}
    return Score(metrics, f1 >= criterion.min_f1 - 1e-9)


def _forecast(criterion: Forecast, answer: dict[str, Any], key: dict[str, Any]) -> Score:
    forecast = {name: _months(_field(answer, name), name) for name in _SERIES}
    actual = {name: np.array(key[name], dtype=float) for name in _SERIES}
    metrics: dict[str, float] = {}
    passed = True
    for name in ("incoming", "outgoing"):
        errors = np.abs(forecast[name] - actual[name])
        for horizon in HORIZONS:
            wape = float(errors[:horizon].sum() / np.abs(actual[name][:horizon]).sum())
            metrics[f"{name}_wape_{horizon}"] = wape
            passed = passed and wape <= criterion.max_wape[_key(horizon)]
        metrics[f"{name}_mae_{MONTHS}"] = float(errors.mean())
    for horizon in HORIZONS:
        last = horizon - 1
        error = abs(forecast["balance"][last] - actual["balance"][last]) / key["average_outgoing"]
        metrics[f"balance_error_{horizon}"] = float(error)
        passed = passed and error <= criterion.max_balance_error[_key(horizon)]
    return Score(metrics | _coverage(answer.get("intervals"), actual), bool(passed))


_SERIES = ("incoming", "outgoing", "balance")


def _key(horizon: int) -> Any:
    return str(horizon)


def _months(value: Any, name: str) -> np.ndarray[tuple[int], np.dtype[np.float64]]:
    if not isinstance(value, list) or len(value) != MONTHS or not all(map(is_number, value)):
        raise AnswerError(f"The field {name!r} is not a list of {MONTHS} numbers")
    return np.array(value, dtype=np.float64)


def _coverage(
    intervals: Any, actual: dict[str, np.ndarray[tuple[int], np.dtype[np.float64]]]
) -> dict[str, float]:
    """Share of real values inside the intervals.

    Intervals are optional.
    """
    if intervals is None:
        return {}
    if not isinstance(intervals, dict):
        raise AnswerError("The field 'intervals' is not an object")
    result = {}
    for name in _SERIES:
        if name not in intervals:
            continue
        limits = intervals[name]
        if not isinstance(limits, dict):
            raise AnswerError(f"The interval of {name!r} is not an object")
        low = _months(limits.get("low"), f"{name}.low")
        high = _months(limits.get("high"), f"{name}.high")
        if (low > high).any():
            raise AnswerError(f"The interval of {name!r} has a low value above the high value")
        inside = (low <= actual[name]) & (actual[name] <= high)
        result[f"{name}_coverage"] = float(inside.mean())
    return result
