"""Tests the baseline and the AI demo system.

They include complete runs through the service with fake AI answers.
"""

import ast
import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest

from demo.ai.agent import AgentError, ModelReply, solve
from demo.ai.app import create_app as create_ai
from demo.ai.prompts import PROMPT_VERSION, TOOLS, output_schema
from demo.ai.tools import run_tool
from demo.baseline.app import answer_case
from demo.baseline.app import create_app as create_baseline
from demo.contract import Request
from evaluator.api import create_app
from evaluator.config import load_settings
from evaluator.run_config import RunConfig, used_models
from evaluator.service import open_service
from evaluator.storage import Case, CaseStore, RunWriter, read_yaml

STORE = CaseStore(Path("dataset"), Path("evaluation"))
CONFIGS = sorted(Path("config/runs").glob("*.yaml"))


def case(scenario: str, number: int = 0) -> Case:
    return STORE.read(f"{scenario}/development").cases[number]


def to_request(item: Case) -> Request:
    return Request(case_id=item.case_id, question=item.key.question, data=item.input.data)


def test_demo_systems_do_not_import_the_evaluator() -> None:
    for path in Path("demo").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            names += [item.name for item in node.names] if isinstance(node, ast.Import) else []
            assert not [name for name in names if name.startswith(("evaluator", "generator"))]


# Baseline


def test_baseline_finds_planted_anomalies() -> None:
    results = [
        (item.key.answer["anomalies"], answer_case(to_request(item)).answer["anomalies"])
        for item in STORE.read("anomalies/development").cases
    ]
    found = sum(item in reported for correct, reported in results for item in correct)
    # It ignores notes, so it has false alarms, but it misses nothing.
    assert found == sum(len(correct) for correct, _ in results)
    assert sum(len(reported) for _, reported in results) > found


def test_baseline_forecast_adds_up() -> None:
    item = case("forecasts")
    answer = answer_case(to_request(item)).answer
    last = item.input.data["history"][-1]["closing"]
    for received, paid, balance in zip(
        answer["incoming"], answer["outgoing"], answer["balance"], strict=True
    ):
        last += received - paid
        assert balance == pytest.approx(last, abs=0.05)


# Agent


def reply(action: dict[str, Any]) -> ModelReply:
    return ModelReply(
        output={"action": action}, model="m", input_tokens=10, output_tokens=5, cost_usd=0.1
    )


def tool(name: str, argument: str = "") -> dict[str, Any]:
    return {"type": "tool", "name": name, "argument": argument}


FINAL = {"type": "final", "explanation": "Nothing.", "answer": {"anomalies": []}}


def script(*actions: dict[str, Any]) -> tuple[Callable[..., Awaitable[ModelReply]], list[Any]]:
    left, seen = list(actions), []

    async def ask(message: dict[str, Any]) -> ModelReply:
        seen.append(json.loads(json.dumps(message)))
        return reply(left.pop(0))

    return ask, seen


def test_agent_uses_a_tool_and_answers() -> None:
    ask, seen = script(tool("check_balances"), FINAL)
    response = asyncio.run(solve(to_request(case("anomalies")), ask))
    assert response.answer == {"anomalies": []}
    assert response.usage.input_tokens == 20
    assert response.usage.cost_usd == pytest.approx(0.2)
    assert "calculated closing" in seen[1]["messages"][-1]["content"]


def test_agent_stops_at_a_repeated_tool_call() -> None:
    ask, seen = script(tool("check_balances"), tool("check_balances"), FINAL)
    with pytest.raises(AgentError, match="repeated"):
        asyncio.run(solve(to_request(case("anomalies")), ask))
    assert len(seen) == 2


def test_agent_stops_after_the_last_step() -> None:
    names = ["Landlord", "a", "b", "c", "d"]
    ask, seen = script(*(tool("list_payments", name) for name in names))
    with pytest.raises(AgentError, match="last step"):
        asyncio.run(solve(to_request(case("anomalies")), ask))
    assert len(seen) == 4
    assert "anyOf" in json.dumps(seen[2]["output_schema"])
    assert "anyOf" not in json.dumps(seen[3]["output_schema"])


@pytest.mark.parametrize(
    "action",
    [
        {},
        {"type": "final"},
        {"type": "final", "explanation": "", "answer": {}},
        tool("unknown"),
        {"type": "final", "explanation": "", "answer": {"anomalies": 5}},
    ],
)
def test_agent_with_wrong_model_output(action: dict[str, Any]) -> None:
    ask, _ = script(action)
    with pytest.raises(AgentError):
        asyncio.run(solve(to_request(case("anomalies")), ask))


def test_all_tools_work_and_have_a_schema() -> None:
    for scenario, tools in TOOLS.items():
        data = case(scenario).input.data
        for name in tools:
            for argument in ("", "incoming", "Landlord", "x" * 1000):
                assert run_tool(name, argument, data)
        assert (
            list(tools)
            == output_schema(scenario, tools_left=True)["properties"]["action"]["anyOf"][0][
                "properties"
            ]["name"]["enum"]
        )


# Configs and complete runs


@pytest.mark.parametrize("path", CONFIGS, ids=lambda path: path.stem)
def test_example_configs_are_valid(path: Path) -> None:
    config = RunConfig.model_validate(read_yaml(path))
    for system in config.systems.values():
        if system.internal_ai:
            assert system.internal_ai.prompt_version == PROMPT_VERSION
    assert set(used_models(config).values()) <= {"claude-haiku-5-5"}


class ByHost(httpx2.AsyncBaseTransport):
    """Sends each request to the app with that host name."""

    def __init__(self, apps: dict[str, Any]) -> None:
        self.apps = {name: httpx2.ASGITransport(app=app) for name, app in apps.items()}

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await self.apps[request.url.host].handle_async_request(request)


@asynccontextmanager
async def whole_demo(path: Path) -> AsyncIterator[httpx2.AsyncClient]:
    """Start the service and both demo systems in one process."""
    small = CaseStore(path / "dataset", path / "evaluation")
    for scenario in ("anomalies", "forecasts"):
        small.write(f"{scenario}/development", STORE.read(f"{scenario}/development").cases[:12])
    settings = load_settings(
        {
            "EVALUATOR_API_KEYS": "key",
            "EVALUATOR_REQUESTS_PER_MINUTE": "10000",
            "EVALUATOR_INTERNAL_KEY": "internal",
            "EVALUATOR_ALLOWED_HOSTS": "baseline,ai-system",
            "EVALUATOR_DATASET_DIR": str(path / "dataset"),
            "EVALUATOR_EVALUATION_DIR": str(path / "evaluation"),
        }
    )
    to_evaluator = ByHost({})
    ai = create_ai(
        {"AI_GATEWAY_URL": "http://evaluator/internal/ai", "AI_GATEWAY_KEY": "internal"},
        to_evaluator,
    )
    systems = ByHost({"baseline": create_baseline(), "ai-system": ai})
    with RunWriter(path / "runs") as storage:
        app = create_app(
            settings,
            storage,
            open_parts=lambda: open_service(settings, storage, systems=systems),
        )
        to_evaluator.apps["evaluator"] = httpx2.ASGITransport(app=app)
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(app.router.lifespan_context(app))
            await stack.enter_async_context(ai.router.lifespan_context(ai))
            yield await stack.enter_async_context(
                httpx2.AsyncClient(
                    transport=to_evaluator,
                    base_url="http://evaluator",
                    headers={"X-API-Key": "key"},
                )
            )


async def finish(http: httpx2.AsyncClient, run_id: str) -> dict[str, Any]:
    while True:
        state: dict[str, Any] = (await http.get(f"/v1/runs/{run_id}")).json()
        if state["status"] != "running":
            return state
        await asyncio.sleep(0.05)


@pytest.mark.parametrize("scenario", ["anomalies", "forecasts"])
def test_complete_demo_run(tmp_path: Path, scenario: str) -> None:
    config = read_yaml(Path(f"config/runs/{scenario}-development.yaml"))

    async def go() -> None:
        async with whole_demo(tmp_path) as http:
            plan = (await http.post("/v1/runs/plan", json=config)).json()
            assert (plan["system_calls"], plan["fake_ai"]) == (72, True)
            # 36 answers x 4 steps and 24 judge calls, each at most
            # $0.006.
            assert plan["real_ai_max_cost_usd"] == pytest.approx(168 * 0.006)
            started = await http.post("/v1/runs", json=config)
            assert started.status_code == 202
            run_id = started.json()["run_id"]
            assert (await http.post("/v1/runs", json=config)).status_code == 409
            state = await finish(http, run_id)
            assert (state["status"], state["finished_calls"]) == ("finished", 72)
            assert state["fake_ai"]
            report = (await http.get(f"/v1/runs/{run_id}/report")).json()
            assert not report["excluded"]
            assert not report["failed"]
            assert any("FAKE AI" in text for text in report["warnings"])
            assert any("same model family (claude)" in text for text in report["warnings"])
            assert report["use"]["B"]["cost_usd"] == 0
            text = (await http.get(f"/v1/runs/{run_id}/report?format=md")).text
            for title in (
                "## Verdict",
                "## Primary metric",
                "## Secondary metrics",
                "They never change the verdict",
                "## Agreement between scores",
                "## Cost and speed",
                "## Failed and excluded cases",
                "FAKE AI",
            ):
                assert title in text
            calls = (await http.get(f"/v1/runs/{run_id}/calls?limit=5")).json()
            assert (calls["total"], len(calls["calls"])) == (72 + 36 + 24, 5)
            labels = await http.post(f"/v1/runs/{run_id}/labels?answers=20")
            assert labels.headers["content-type"].startswith("text/csv")
            filled = "\n".join(
                [labels.text.splitlines()[0]]
                + [f"{line.split(',')[0]},,,,,,3" for line in _label_rows(labels.text)]
            )
            saved = await http.put(f"/v1/runs/{run_id}/labels", json={"csv": filled})
            assert saved.json() == {"labels": 20}

    asyncio.run(go())


def _label_rows(text: str) -> list[str]:
    # Questions contain line ends, so only lines that start with an id
    # are rows.
    return [
        line
        for line in text.splitlines()
        if len(line.split(",")[0]) == 16 and set(line.split(",")[0]) <= set("0123456789abcdef")
    ]


def test_internal_endpoint_and_errors(tmp_path: Path) -> None:
    message = {
        "call_id": "x",
        "prompt_version": "ai-1",
        "request": {
            "system": "s",
            "messages": [{"role": "user", "content": "x"}],
            "output_schema": {},
        },
    }

    async def go() -> None:
        async with whole_demo(tmp_path) as http:
            # The key of the API is not valid here, and the other way
            # round.
            assert (await http.post("/internal/ai", json=message)).status_code == 401
            internal = {"X-Internal-Key": "internal"}
            refused = await http.post("/internal/ai", json=message, headers=internal)
            assert refused.status_code == 409
            headers = {"X-API-Key": "internal"}
            assert (await http.get("/v1/runs", headers=headers)).status_code == 401

            secret = {"name": "x", "system_a": {"api_key_env": "sk-very-secret"}}
            invalid = await http.post("/v1/runs", json=secret)
            assert invalid.status_code == 422
            assert "sk-very-secret" not in invalid.text
            large = await http.post("/v1/runs", content=b"x" * 2_000_001)
            assert large.status_code == 413

            async def parts() -> AsyncIterator[bytes]:
                yield b"{}"

            assert (await http.post("/v1/runs", content=parts())).status_code == 411
            for method, path in (
                ("GET", "/v1/runs/nope"),
                ("POST", "/v1/runs/nope/resume"),
                ("POST", "/v1/runs/nope/labels"),
                ("GET", "/v1/runs/nope/calls"),
            ):
                assert (await http.request(method, path)).status_code == 404
            assert (await http.post("/v1/runs/nope/pause")).status_code == 409

    asyncio.run(go())


def test_saved_files_hold_no_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secrets = {"SYSTEM_KEY_X": "system-secret-1", "ANTHROPIC_API_KEY": "provider-secret-1"}
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    config = read_yaml(Path("config/runs/forecasts-development.yaml"))
    config["system_a"]["api_key_env"] = "SYSTEM_KEY_X"

    async def go() -> None:
        async with whole_demo(tmp_path) as http:
            run_id = (await http.post("/v1/runs", json=config)).json()["run_id"]
            assert (await finish(http, run_id))["status"] == "finished"

    asyncio.run(go())
    files = [path for path in (tmp_path / "runs").rglob("*") if path.is_file()]
    assert len(files) >= 6
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not [value for value in secrets.values() if value in text]
