"""Tests the settings, the REST API and the command-line tool."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from evaluator.api import create_app
from evaluator.cli import main
from evaluator.config import (
    DEMO_INTERNAL_KEY,
    PATH_SETTINGS,
    Settings,
    SettingsError,
    load_settings,
)
from evaluator.records import RunManifest
from evaluator.storage import RunWriter

KEY = {"X-API-Key": "secret-key"}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def runs(tmp_path: Path) -> Iterator[RunWriter]:
    with RunWriter(tmp_path) as storage:
        manifest = RunManifest(
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            seed=1,
            case_set_hash="abc",
            prompt_versions={},
            models={},
            config={},
        )
        storage.create_run("r1", manifest)
        yield storage


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(runs: RunWriter, clock: Clock) -> TestClient:
    settings = load_settings(
        {"EVALUATOR_API_KEYS": "other, secret-key", "EVALUATOR_REQUESTS_PER_MINUTE": "5"}
    )
    return TestClient(create_app(settings, runs, clock), raise_server_exceptions=False)


def test_health_needs_no_key(client: TestClient) -> None:
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "path", ["/v1/runs", "/v1/runs/r1", "/docs", "/openapi.json", "/unknown", "/health/"]
)
def test_everything_else_needs_a_key(client: TestClient, path: str) -> None:
    assert client.get(path, follow_redirects=False).status_code == 401
    wrong = client.get(path, headers={"X-API-Key": "wrong"}, follow_redirects=False)
    assert wrong.status_code == 401


def test_no_configured_key_means_no_access(runs: RunWriter) -> None:
    client = TestClient(create_app(load_settings({}), runs))
    assert client.get("/v1/runs", headers={"X-API-Key": ""}).status_code == 401


def test_runs_and_reports(client: TestClient, runs: RunWriter) -> None:
    assert client.get("/v1/runs", headers=KEY).json() == {"runs": ["r1"]}
    assert client.get("/v1/runs/r1/report", headers=KEY).status_code == 404
    runs.write_report("r1", {"verdict": "INVALID"}, "# Report")
    assert client.get("/v1/runs/r1/report", headers=KEY).json() == {"verdict": "INVALID"}
    assert client.get("/v1/runs/r1/report?format=md", headers=KEY).text == "# Report"
    assert client.get("/v1/runs/nope", headers=KEY).status_code == 404


def test_request_limit_per_key(client: TestClient, clock: Clock) -> None:
    codes = [client.get("/v1/runs", headers=KEY).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert client.get("/v1/runs", headers={"X-API-Key": "other"}).status_code == 200
    clock.now = 60.0
    assert client.get("/v1/runs", headers=KEY).status_code == 200


def test_money_limits_and_ai_are_off_by_default() -> None:
    settings = load_settings({"PATH": "ignored"})
    assert not settings.ai_enabled
    assert settings.daily_budget_microusd == 0


def test_settings_errors_name_the_variable_but_not_the_value() -> None:
    with pytest.raises(SettingsError, match="EVALUATOR_MAX_REPEATS") as error:
        load_settings({"EVALUATOR_MAX_REPEATS": "sk-secret", "EVALUATOR_TYPO": "1"})
    assert "EVALUATOR_TYPO" in str(error.value)
    assert "sk-secret" not in str(error.value)


def test_settings_do_not_show_keys() -> None:
    assert "abc123" not in repr(load_settings({"EVALUATOR_API_KEYS": "abc123"}))


def test_example_env_file_is_complete_and_shows_the_defaults() -> None:
    lines = Path(".env.example").read_text(encoding="utf-8").splitlines()
    pairs = [line.split("=", 1) for line in lines if line and not line.startswith("#")]
    values = {name: value for name, value in pairs if name.startswith("EVALUATOR_")}
    names = {name.removeprefix("EVALUATOR_").lower() for name in values}
    assert names | PATH_SETTINGS == set(Settings.model_fields)
    different = PATH_SETTINGS | {"allowed_hosts", "internal_key"}
    example = load_settings(values).model_dump(exclude=different)
    assert example == load_settings({}).model_dump(exclude=different)


def test_ai_example_file_differs_only_in_the_ai_settings() -> None:
    def read(name: str) -> dict[str, str]:
        lines = Path(name).read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))

    normal, ai = read(".env.example"), read(".env.ai.example")
    assert set(normal) == set(ai)
    assert {name: value for name, value in ai.items() if value != normal[name]} == {
        "EVALUATOR_INTERNAL_KEY": "",
        "EVALUATOR_MAX_COST_PER_CALL_MICROUSD": "10000",
        "EVALUATOR_MAX_COST_PER_RUN_MICROUSD": "15000000",
        "EVALUATOR_DAILY_BUDGET_MICROUSD": "20000000",
        "EVALUATOR_MONTHLY_BUDGET_MICROUSD": "50000000",
    }
    # Copying the file alone never starts real calls.
    values = {name: value for name, value in ai.items() if name.startswith("EVALUATOR_")}
    assert not load_settings(values).ai_enabled
    with pytest.raises(SettingsError, match="INTERNAL_KEY"):
        load_settings(values | {"EVALUATOR_AI_ENABLED": "true"})


def test_real_ai_calls_need_an_own_internal_key() -> None:
    for key in ("", DEMO_INTERNAL_KEY):
        with pytest.raises(SettingsError, match="INTERNAL_KEY"):
            load_settings({"EVALUATOR_AI_ENABLED": "true", "EVALUATOR_INTERNAL_KEY": key})
    assert load_settings(
        {"EVALUATOR_AI_ENABLED": "true", "EVALUATOR_INTERNAL_KEY": "own"}
    ).ai_enabled


def test_command_line_reads_while_the_service_holds_the_lock(
    runs: RunWriter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("EVALUATOR_RUNS_DIR", str(tmp_path))
    runs.write_report("r1", {}, "# Report")
    assert main(["runs"]) == 0
    assert main(["report", "r1"]) == 0
    assert capsys.readouterr().out == "r1\n# Report\n"
    assert main(["report", "nope"]) == 1
    assert "not found" in capsys.readouterr().err
    assert main(["serve"]) == 1
    assert "already writing" in capsys.readouterr().err
