"""Tests the automatic scores and reading of test cases."""

import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from evaluator.scoring.automatic import AnswerError, Score, score_answer
from evaluator.scoring.criteria import Automatic, Criterion
from evaluator.storage import Case, CaseInput, CaseKey, CaseStore, StorageError

READER: TypeAdapter[Any] = TypeAdapter(Criterion)
ITEMS = [{"id": "T1", "type": "x"}, {"id": "T2", "type": "y"}]
SET = {"name": "found", "type": "set", "field": "items", "keys": ["id", "type"], "min_f1": 0.8}
LIMITS = {"1": 0.1, "3": 0.1, "6": 0.1}
FORECAST = {"name": "f", "type": "forecast", "max_wape": LIMITS, "max_balance_error": LIMITS}
KEY = {
    "incoming": [100.0] * 6,
    "outgoing": [50.0] * 6,
    "balance": [50.0, 100.0, 150.0, 200.0, 250.0, 300.0],
    "average_outgoing": 50.0,
}


def score(config: dict[str, Any], answer: dict[str, Any], key: dict[str, Any]) -> Score:
    criterion: Automatic = READER.validate_python(config)
    return score_answer(criterion, answer, key)


@pytest.mark.parametrize(
    ("value", "passed"), [("yes", True), ("Yes", False), (True, False), (None, False)]
)
def test_exact(value: object, passed: bool) -> None:
    config = {"name": "e", "type": "exact", "field": "v"}
    assert score(config, {"v": value}, {"v": "yes"}).passed is passed


def test_exact_keeps_true_and_one_apart() -> None:
    config = {"name": "e", "type": "exact", "field": "v"}
    assert not score(config, {"v": 1}, {"v": True}).passed


@pytest.mark.parametrize(
    ("value", "relative", "passed"),
    [(10.1, False, True), (10.11, False, False), (11, True, True), (11.1, True, False)],
)
def test_number(value: float, relative: bool, passed: bool) -> None:
    config = {"name": "n", "type": "number", "field": "v", "tolerance": 0.1, "relative": relative}
    assert score(config, {"v": value}, {"v": 10}).passed is passed


def test_set_metrics() -> None:
    result = score(SET, {"items": [ITEMS[0], {"id": "T9", "type": "x"}]}, {"items": ITEMS})
    assert result.metrics["precision"] == result.metrics["recall"] == result.metrics["f1"] == 0.5
    assert (result.metrics["found"], result.metrics["false_alarms"], result.metrics["missed"]) == (
        1,
        1,
        1,
    )
    assert not result.passed


def test_set_threshold_and_extra_fields() -> None:
    # Two of two found with one false alarm: F1 = 4/5, exactly the
    # threshold.
    items = [*ITEMS, {"id": "T3", "type": "x", "comment": "?"}]
    assert score(SET, {"items": items}, {"items": ITEMS}).passed
    assert score(SET, {"items": [*ITEMS, *ITEMS]}, {"items": ITEMS}).metrics["f1"] == 1
    assert score(SET, {"items": []}, {"items": ITEMS}).metrics["f1"] == 0


def test_clean_case_passes_only_without_reports() -> None:
    clean = score(SET, {"items": []}, {"items": []})
    assert clean.passed
    assert "f1" not in clean.metrics
    assert not score(SET, {"items": ITEMS[:1]}, {"items": []}).passed


def test_forecast_errors() -> None:
    answer = {
        "incoming": [110.0, 90.0, 100.0, 100.0, 100.0, 100.0],
        "outgoing": [50.0] * 6,
        "balance": [55.0, 100.0, 150.0, 200.0, 250.0, 305.0],
    }
    result = score(FORECAST, answer, KEY)
    assert result.metrics["incoming_wape_1"] == pytest.approx(0.10)
    assert result.metrics["incoming_wape_3"] == pytest.approx(20 / 300)
    assert result.metrics["incoming_mae_6"] == pytest.approx(20 / 6)
    assert result.metrics["balance_error_1"] == pytest.approx(0.10)
    assert result.metrics["balance_error_3"] == 0
    assert result.passed
    answer["balance"][5] = 306.0
    assert not score(FORECAST, answer, KEY).passed


def test_forecast_interval_coverage() -> None:
    answer = {name: KEY[name] for name in ("incoming", "outgoing", "balance")}
    limits = {"low": [90.0] * 6, "high": [110.0] * 3 + [95.0] * 3}
    result = score(FORECAST, answer | {"intervals": {"incoming": limits}}, KEY)
    assert result.metrics["incoming_coverage"] == 0.5
    assert "outgoing_coverage" not in result.metrics


@pytest.mark.parametrize(
    ("config", "answer", "key"),
    [
        (SET, {}, {"items": []}),
        (SET, {"items": "T1"}, {"items": []}),
        (SET, {"items": ["T1"]}, {"items": []}),
        (SET, {"items": [{"id": 1, "type": "x"}]}, {"items": []}),
        (SET, {"items": ITEMS * 501}, {"items": []}),
        ({"name": "n", "type": "number", "field": "v", "tolerance": 1}, {"v": True}, {"v": 1}),
        ({"name": "n", "type": "number", "field": "v", "tolerance": 1}, {"v": math.nan}, {"v": 1}),
        ({"name": "n", "type": "number", "field": "v", "tolerance": 1}, {"v": 10**400}, {"v": 1}),
        (FORECAST, {"incoming": [1.0] * 5, "outgoing": [1.0] * 6, "balance": [1.0] * 6}, KEY),
        (
            FORECAST,
            {**KEY, "intervals": {"incoming": {"low": [2.0] * 6, "high": [1.0] * 6}}},
            KEY,
        ),
        (FORECAST, {**KEY, "intervals": []}, KEY),
    ],
)
def test_answers_that_cannot_be_scored(
    config: dict[str, Any], answer: dict[str, Any], key: dict[str, Any]
) -> None:
    with pytest.raises(AnswerError):
        score(config, answer, key)


@pytest.mark.parametrize(
    "config",
    [
        {**SET, "min_f1": 0},
        {**SET, "unknown": 1},
        {**FORECAST, "max_wape": {"1": 0.1}},
        {"name": "r", "type": "rubric", "instructions": "x", "scale": 5, "min_score": 6},
        {"name": "Bad Name", "type": "exact", "field": "v"},
    ],
)
def test_invalid_criteria(config: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        READER.validate_python(config)


def make_case(number: int) -> Case:
    case_id = f"c{number}"
    key = CaseKey(case_id=case_id, company="Company", question="?", answer={"secret": 7})
    return Case(CaseInput(case_id=case_id, data={}), key)


def test_case_store(tmp_path: Path) -> None:
    store = CaseStore(tmp_path / "in", tmp_path / "key")
    store.write("a/b", [make_case(1), make_case(2)])
    first = store.read("a/b")
    assert [case.case_id for case in first.cases] == ["c1", "c2"]
    store.write("a/b", [make_case(1), make_case(3)])
    assert store.read("a/b").hash != first.hash


def test_case_store_errors(tmp_path: Path) -> None:
    store = CaseStore(tmp_path / "in", tmp_path / "key")
    for name in ("../a/b", "a", "a/../b", "/a/b", "a/b/c"):
        with pytest.raises(StorageError, match="Invalid"):
            store.read(name)
    with pytest.raises(StorageError, match="not found"):
        store.read("a/b")
    store.write("a/b", [make_case(1), make_case(1)])
    with pytest.raises(StorageError, match="repeated"):
        store.read("a/b")
    store.write("a/b", [make_case(1)])
    (tmp_path / "in" / "a" / "b.jsonl").write_text('{"case_id": "c2", "data": {}}\n')
    with pytest.raises(StorageError, match="don't match"):
        store.read("a/b")
    (tmp_path / "key" / "a" / "b.jsonl").write_text('{"case_id": "c2", "secret": 7}\n')
    with pytest.raises(StorageError, match="line 1 is damaged") as error:
        store.read("a/b")
    assert "7" not in str(error.value).split("line 1")[1]
