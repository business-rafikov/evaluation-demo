"""Tests the contract for tested systems and the fake system."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from demo.fake.app import FakeConfig, FakeSystem, create_app
from evaluator.contract import SystemRequest, SystemResponse
from scripts.write_contract import CONTRACT, render

CASES = [f"case-{number}" for number in range(4000)]


def results(repeats: int = 1, **config: float) -> list[list[bool]]:
    system = FakeSystem(FakeConfig.model_validate(config))
    return [[system.is_correct(case) for _ in range(repeats)] for case in CASES]


def share(values: list[bool]) -> float:
    return sum(values) / len(values)


def test_openapi_file_is_up_to_date() -> None:
    assert CONTRACT.read_text(encoding="utf-8") == render()


@pytest.mark.parametrize(
    "response",
    [
        {"answer": {}},
        {"answer": [], "explanation": ""},
        {"answer": {}, "explanation": "", "usage": {"model": "m"}},
        {
            "answer": {},
            "explanation": "",
            "usage": {"model": "m", "input_tokens": -1, "output_tokens": 0, "cost_usd": 0},
        },
        {
            "answer": {},
            "explanation": "",
            "usage": {"model": "m", "input_tokens": 1, "output_tokens": 0, "cost_usd": "inf"},
        },
    ],
)
def test_invalid_responses_are_rejected(response: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SystemResponse.model_validate(response)


def test_missing_usage_stays_unknown() -> None:
    assert SystemResponse.model_validate({"answer": {}, "explanation": ""}).usage is None


def test_request_cannot_carry_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SystemRequest.model_validate({"case_id": "c", "question": "", "data": {}, "key": 1})


def test_fake_system_follows_the_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_ACCURACY", "1")
    request = SystemRequest(case_id="c1", question="Sum?", data={"numbers": [1, 2, 3]})
    reply = TestClient(create_app()).post("/answer", json=request.model_dump())
    assert SystemResponse.model_validate(reply.json()).answer == {"sum": 6}


def test_fake_system_with_zero_accuracy_is_always_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_ACCURACY", "0")
    body = {"case_id": "c1", "question": "", "data": {"numbers": [1, 2, 3]}}
    assert TestClient(create_app()).post("/answer", json=body).json()["answer"] != {"sum": 6}


@pytest.mark.parametrize("noise", [0.0, 0.5, 1.0])
@pytest.mark.parametrize("accuracy", [0.5, 0.8])
def test_fake_accuracy_is_as_configured(accuracy: float, noise: float) -> None:
    # Four standard errors for 4,000 cases are at most 0.032.
    measured = share([row[0] for row in results(accuracy=accuracy, repeat_noise=noise, seed=3)])
    assert measured == pytest.approx(accuracy, abs=0.032)


def test_repeats_agree_without_noise_and_differ_with_it() -> None:
    assert all(len(set(row)) == 1 for row in results(repeats=3, accuracy=0.5))
    changed = share(
        [len(set(row)) > 1 for row in results(repeats=3, accuracy=0.5, repeat_noise=1)]
    )
    assert changed == pytest.approx(0.75, abs=0.032)


def test_seed_controls_whether_systems_fail_on_the_same_cases() -> None:
    low = results(accuracy=0.5, seed=1)
    high = results(accuracy=0.6, seed=1)
    other = results(accuracy=0.6, seed=2)
    assert all(better[0] for worse, better in zip(low, high, strict=True) if worse[0])
    differ = share([a != b for a, b in zip(low, other, strict=True)])
    assert differ == pytest.approx(0.5, abs=0.032)


def test_demo_code_does_not_import_the_evaluator() -> None:
    for path in Path("demo").rglob("*.py"):
        code = path.read_text(encoding="utf-8")
        assert "import evaluator" not in code, path
        assert "from evaluator" not in code, path
