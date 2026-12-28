"""Tests complete runs, from the first call to the report.

They use simulated systems, and include failures, pause and resume.
"""

import asyncio
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest

from evaluator.ai.connector import CallLimits, Connector
from evaluator.ai.types import Adapter, AIAnswerError, AIServiceError, ProviderError, RawReply
from evaluator.analysis import latest_calls
from evaluator.budget import Budget, BudgetExceededError
from evaluator.config import load_settings
from evaluator.engine import Engine, EngineError
from evaluator.gateway import CALL_HEADER, Gateway, GatewayRequest, NotAllowedError
from evaluator.labels import LabelError, parse
from evaluator.report import _cases_needed, _text
from evaluator.run_config import ConfigError, RunConfig
from evaluator.storage import (
    Case,
    CaseInput,
    CaseKey,
    CaseStore,
    ResumeError,
    RunWriter,
    StorageError,
)
from evaluator.systems import JsonClient
from tests.helpers import HOSTS, MODEL, ScriptedAdapter, limits, no_wait, ok, request

CASES = 40
type Reply = dict[str, Any] | int
type System = Callable[[str, int], Reply]


def answer(value: int, **extra: Any) -> dict[str, Any]:
    return {"answer": {"sum": value}, "explanation": f"It is {value}.", **extra}


def right(case_id: str, call: int) -> Reply:
    return answer(int(case_id[1:]))


def wrong(case_id: str, call: int) -> Reply:
    return answer(-1)


@dataclass
class World:
    """Everything around the engine.

    It survives a restart of the engine.
    """

    path: Path
    systems: dict[str, System]
    adapter: Adapter = field(default_factory=lambda: ScriptedAdapter(ok('{"value": 1}')))
    money: int = 100_000_000
    calls: list[tuple[str, str]] = field(default_factory=list)
    bodies: list[dict[str, Any]] = field(default_factory=list)
    settings: dict[str, str] = field(default_factory=dict)
    gateway: Gateway | None = None
    uses_ai: bool = False
    after_call: Callable[[Engine], None] = lambda engine: None

    def __post_init__(self) -> None:
        self.write_cases()

    def write_cases(self, count: int = CASES) -> None:
        cases = [
            Case(
                CaseInput(case_id=f"c{n}", data={"numbers": [n]}),
                CaseKey(
                    case_id=f"c{n}", company=f"Company {n}", question="Sum?", answer={"sum": n}
                ),
            )
            for n in range(count)
        ]
        self.store.write("sums/test", cases)

    @property
    def store(self) -> CaseStore:
        return CaseStore(self.path / "dataset", self.path / "evaluation")

    def run[T](self, action: Callable[[Engine, RunWriter], T]) -> T:
        """Start the engine, act, wait for the end and stop it."""

        async def go() -> T:
            with RunWriter(self.path / "runs") as storage:
                settings = load_settings(
                    {
                        "EVALUATOR_ALLOWED_HOSTS": "a,b,judge",
                        "EVALUATOR_MAX_COST_PER_RUN_MICROUSD": "1000000",
                        **self.settings,
                    }
                )
                budget = Budget(storage, limits(self.money))
                connector = Connector(
                    {"m": MODEL, "other": MODEL},
                    {"fake": self.adapter},
                    budget,
                    CallLimits(20_000, 8_000, 0),
                    enabled=True,
                    allowed_hosts=HOSTS,
                    wait=no_wait,
                )
                gateway = self.gateway = Gateway(connector, 2)
                engine: list[Engine] = []

                async def handle(message: httpx2.Request) -> httpx2.Response:
                    name, body = message.url.host, json.loads(message.content)
                    self.calls.append((name, body.get("case_id", "")))
                    self.bodies.append(body)
                    if name == "b" and self.uses_ai:
                        try:
                            await gateway.complete(
                                GatewayRequest(
                                    call_id=message.headers[CALL_HEADER],
                                    prompt_version="v1",
                                    request=request(),
                                )
                            )
                        except (
                            AIAnswerError,
                            AIServiceError,
                            BudgetExceededError,
                            NotAllowedError,
                        ):
                            return httpx2.Response(422)
                    number = Counter(self.calls)[self.calls[-1]] - 1
                    reply = self.systems[name](body.get("case_id", ""), number)
                    self.after_call(engine[0])
                    if isinstance(reply, int):
                        return httpx2.Response(reply)
                    return httpx2.Response(200, json=reply)

                async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as http:
                    client = JsonClient(
                        http,
                        settings.allowed_hosts,
                        max_response_bytes=10_000,
                        max_retries=1,
                        wait=no_wait,
                    )
                    engine.append(
                        Engine(
                            settings,
                            storage,
                            self.store,
                            connector,
                            budget,
                            gateway,
                            client,
                            resamples=499,
                        )
                    )
                    result = action(engine[0], storage)
                    if isinstance(result, asyncio.Future):
                        await asyncio.wait([result])
                    await engine[0].wait()
                    return result

        return asyncio.run(go())

    def report(self, run_id: str) -> dict[str, Any]:
        text = (self.path / "runs" / run_id / "report.json").read_text(encoding="utf-8")
        data: dict[str, Any] = json.loads(text)
        return data

    def start(self, config: RunConfig) -> str:
        return self.run(lambda engine, _: engine.start(config))

    def resume(self, run_id: str) -> None:
        self.run(lambda engine, _: engine.resume(run_id))


def config(**changes: Any) -> RunConfig:
    values: dict[str, Any] = {
        "name": "Test",
        "system_a": {"name": "First", "url": "http://a/answer"},
        "system_b": {"name": "Second", "url": "http://b/answer"},
        "case_set": "sums/test",
        "criteria": [{"name": "sum", "type": "number", "field": "sum", "tolerance": 0}],
        "primary_metric": "sum.passed",
        "repeats": 2,
        "limits": {"budget_usd": 1},
    }
    return RunConfig.model_validate(values | changes)


RUBRIC = {"name": "clear", "type": "rubric", "instructions": "Clear?", "scale": 5, "min_score": 4}


def judged_config(**changes: Any) -> RunConfig:
    criteria = [*config().model_dump(mode="json")["criteria"], RUBRIC]
    return config(**{"criteria": criteria, "judge": {"model": "m"}} | changes)


def ai_config(**changes: Any) -> RunConfig:
    system = {
        "name": "Second",
        "url": "http://b/answer",
        "internal_ai": {"model": "m", "prompt_version": "v1"},
    }
    return config(**{"system_b": system} | changes)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path, {"a": right, "b": right})


def test_better_system_wins(world: World) -> None:
    world.systems["a"] = lambda case_id, call: (
        wrong(case_id, call) if int(case_id[1:]) < 20 else right(case_id, call)
    )
    report = world.report(world.start(config()))
    assert report["verdict"]["result"] == "B BETTER"
    assert report["primary"]["mean_a"] == 0.5
    assert report["primary"]["mean_b"] == 1.0
    assert report["status"] == "finished"
    assert len(world.calls) == CASES * 2 * 2


def test_small_equal_run_is_not_enough_data(world: World) -> None:
    report = world.report(world.start(config()))
    assert report["verdict"]["result"] == "NOT ENOUGH DATA"
    assert report["verdict"]["cases_needed"] == 100
    assert report["use"]["A"]["cost_usd"] == "unknown"


def test_systems_get_only_the_contract_fields_in_random_mixed_order(world: World) -> None:
    world.start(config(limits={"parallel_calls": 1}))
    assert all(set(body) == {"case_id", "question", "data"} for body in world.bodies)
    pairs = [world.calls[i : i + 2] for i in range(0, len(world.calls), 2)]
    assert all({name for name, _ in pair} == {"a", "b"} for pair in pairs)
    assert all(pair[0][1] == pair[1][1] for pair in pairs)
    assert 0.3 < sum(pair[0][0] == "a" for pair in pairs) / len(pairs) < 0.7
    order = [pair[0][1] for pair in pairs]
    assert order != sorted(order, key=lambda name: int(name[1:]))
    first = list(world.calls)
    world.calls.clear()
    world.start(config(limits={"parallel_calls": 1}))
    assert world.calls == first


def test_failed_answers_count_against_the_system(world: World) -> None:
    world.systems["b"] = lambda case_id, call: (
        500
        if case_id == "c1"
        else {"answer": {}, "explanation": ""}
        if case_id == "c2"
        else right(case_id, call)
    )
    report = world.report(world.start(config()))
    assert report["primary"]["mean_b"] == pytest.approx(38 / 40)
    assert report["primary"]["mean_a"] == 1
    assert report["cases"]["compared"] == CASES
    assert not report["excluded"]
    assert {(item["system"], item["case_id"]) for item in report["failed"]} == {
        ("B", "c1"),
        ("B", "c2"),
    }
    # Every failed call was tried twice.
    assert Counter(world.calls)["b", "c1"] == 4


def test_a_retry_can_save_a_call(world: World) -> None:
    world.systems["b"] = lambda case_id, call: 503 if call == 0 else right(case_id, call)
    report = world.report(world.start(config()))
    assert report["primary"]["mean_b"] == 1
    assert report["use"]["B"]["failed"] == 0


def test_pause_and_resume_does_not_repeat_calls(world: World) -> None:
    def pause(engine: Engine) -> None:
        if len(world.calls) == 30:
            engine.pause(engine._active.run_id if engine._active else "")

    world.after_call = pause
    run_id = world.start(config())
    first = world.report(run_id)
    assert (first["status"], first["verdict"]["result"]) == ("paused", "INVALID")
    assert len(world.calls) < 40
    world.after_call = lambda engine: None
    world.resume(run_id)
    report = world.report(run_id)
    assert report["status"] == "finished"
    assert Counter(world.calls) == {(s, f"c{n}"): 2 for s in "ab" for n in range(CASES)}
    # The result is the same as without the pause.
    assert report["primary"] == world.report(world.start(config()))["primary"]
    with pytest.raises(EngineError, match="finished"):
        world.resume(run_id)


def test_crash_and_resume(world: World) -> None:
    run_id = world.start(config())
    folder = world.path / "runs" / run_id
    calls = (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    (folder / "calls.jsonl").write_text("".join(calls[:100]) + calls[100][:50], encoding="utf-8")
    for name in ("report.json", "report.md", "scores.jsonl"):
        (folder / name).unlink()
    world.calls.clear()
    state = world.run(lambda engine, _: engine.status(run_id))
    assert (state["status"], state["finished_calls"]) == ("interrupted", 100)
    world.resume(run_id)
    assert len(world.calls) == 60
    assert world.report(run_id)["status"] == "finished"
    scores = (folder / "scores.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(scores) == 160


def test_crash_before_the_report(world: World) -> None:
    run_id = world.start(config())
    (world.path / "runs" / run_id / "report.json").unlink()
    world.calls.clear()
    world.resume(run_id)
    assert not world.calls
    assert world.report(run_id)["status"] == "finished"


def test_resume_refuses_changed_inputs(world: World) -> None:
    world.after_call = lambda engine: (
        engine.pause(engine._active.run_id) if engine._active else None
    )
    run_id = world.start(config())
    world.settings["EVALUATOR_MAX_OUTPUT_TOKENS"] = "10"
    with pytest.raises(ResumeError, match="settings"):
        world.resume(run_id)
    world.settings.clear()
    world.write_cases(CASES + 1)
    with pytest.raises(ResumeError, match="case_set_hash"):
        world.resume(run_id)
    with pytest.raises(StorageError, match="has changed"):
        world.run(lambda engine, _: engine.create_labels(run_id, 1))


def test_only_one_run_at_a_time(world: World) -> None:
    def twice(engine: Engine, _: RunWriter) -> None:
        engine.start(config())
        with pytest.raises(EngineError, match="still running"):
            engine.start(config())

    world.run(twice)


# Judge


class JudgeAdapter:
    """Gives a fixed score. Some answers make it fail."""

    def __init__(self, fail_on: tuple[str, ...] = ()) -> None:
        self.fail_on = fail_on
        self.prompts: list[str] = []

    async def complete(self, name: str, model: Any, message: Any, tokens: int) -> RawReply:
        text = message.messages[0].content
        self.prompts.append(message.system + text)
        if any(f'"reference": "{{\\"sum\\": {number}}}"' in text for number in self.fail_on):
            raise ProviderError("down", retryable=False, charged=False)
        return ok('{"score": 5, "reason": "Good"}')


def test_judge_scores_only_the_first_repeat_and_is_blind(world: World) -> None:
    judge = JudgeAdapter()
    world.adapter = judge
    report = world.report(world.start(judged_config()))
    assert len(judge.prompts) == CASES * 2
    for word in ("First", "Second", "http://", "system_a", '"c1"'):
        assert not any(word in prompt for prompt in judge.prompts)
    assert report["judge_cost_usd"] == pytest.approx(CASES * 2 * 20 / 1_000_000)
    assert report["agreement"][0]["passed"]["raw"] == 1
    assert "model family of First and Second is not given" in report["warnings"][0]


def test_judge_failure_excludes_the_case_for_both_systems(world: World) -> None:
    world.adapter = JudgeAdapter(fail_on=("7",))
    report = world.report(world.start(judged_config()))
    assert [item["case_id"] for item in report["excluded"]] == ["c7"]
    assert report["excluded"][0]["reason"] == "Judge: down"
    assert report["cases"]["compared"] == CASES - 1
    assert report["status"] == "finished"


def test_many_judge_failures_pause_the_run_and_resume_tries_again(world: World) -> None:
    world.adapter = JudgeAdapter(fail_on=tuple(map(str, range(CASES))))
    run_id = world.start(judged_config())
    report = world.report(run_id)
    assert report["status"] == "paused"
    assert report["verdict"]["result"] == "INVALID"
    assert len(world.calls) < 20
    world.adapter = JudgeAdapter()
    world.resume(run_id)
    report = world.report(run_id)
    assert report["status"] == "finished"
    assert not report["excluded"]
    assert len(world.calls) == CASES * 4


def test_same_model_family_gives_a_warning(world: World) -> None:
    world.adapter = JudgeAdapter()
    system = {"name": "Second", "url": "http://b/answer", "model_family": "Test"}
    report = world.report(world.start(judged_config(system_b=system)))
    assert any("same model family (test)" in text for text in report["warnings"])


def test_external_judge(world: World) -> None:
    world.systems["judge"] = lambda case_id, call: {"score": 3, "reason": "Fine"}
    report = world.report(world.start(judged_config(judge={"url": "http://judge/score"})))
    assert report["judge_cost_usd"] == "unknown"
    clear = next(item for item in report["secondary"] if item["metric"] == "clear.score")
    assert clear["mean_a"] == 3


# AI systems


def test_ai_system_costs_are_measured_by_the_service(world: World) -> None:
    world.uses_ai = True
    report = world.report(world.start(ai_config()))
    assert report["use"]["B"]["cost_usd"] == pytest.approx(CASES * 2 * 20 / 1_000_000)
    assert report["use"]["A"]["cost_usd"] == "unknown"


def test_used_up_budget_pauses_and_a_higher_one_continues(world: World) -> None:
    world.uses_ai = True
    world.money = 5_000
    run_id = world.start(ai_config())
    report = world.report(run_id)
    assert report["status"] == "paused"
    assert "money limit" in report["stop_reason"]
    assert not report["failed"]
    assert not report["excluded"]
    world.money = 100_000_000
    world.resume(run_id)
    report = world.report(run_id)
    assert report["status"] == "finished"
    assert report["cases"]["compared"] == CASES


def test_provider_failure_is_not_the_fault_of_the_system(world: World) -> None:
    world.uses_ai = True
    world.adapter = ScriptedAdapter(
        ProviderError("down", retryable=False, charged=False),
        ok(),
    )
    report = world.report(world.start(ai_config(limits={"budget_usd": 1, "parallel_calls": 1})))
    assert len(report["excluded"]) == 1
    assert not report["failed"]


def test_refusal_is_a_failed_case(world: World) -> None:
    world.uses_ai = True
    world.adapter = ScriptedAdapter(RawReply("", 1, 1, "refused"), ok())
    report = world.report(world.start(ai_config(limits={"budget_usd": 1, "parallel_calls": 1})))
    assert len(report["failed"]) == 1
    assert not report["excluded"]


def test_wrong_prompt_version_stops_the_run(world: World) -> None:
    world.uses_ai = True
    system = ai_config().model_dump(mode="json")["system_b"]
    system["internal_ai"]["prompt_version"] = "v2"
    report = world.report(world.start(config(system_b=system)))
    assert report["status"] == "paused"
    assert "prompt version" in report["stop_reason"]


# Plan and config checks


def test_dry_run_makes_no_calls(world: World) -> None:
    plan = world.run(
        lambda engine, _: engine.plan(
            RunConfig.model_validate(
                judged_config().model_dump(mode="json")
                | {"system_b": ai_config().model_dump(mode="json")["system_b"]}
            )
        )
    )
    assert plan.system_calls == 160
    assert plan.max_ai_calls == 80 * 4
    assert plan.max_judge_calls == 80
    assert plan.real_ai_max_cost_microusd == (320 + 80) * 6_000
    assert not world.calls
    assert not (world.path / "runs" / "costs.jsonl").exists()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"system_a": {"name": "X", "url": "http://evil/"}}, "evil is not in"),
        ({"system_a": {"name": "X", "url": "http://a/", "api_key_env": "SYSTEM_KEY_X"}}, "KEY_X"),
        ({"repeats": 6}, "Repeats"),
        ({"limits": {"parallel_calls": 9}}, "parallel_calls"),
        ({"limits": {"timeout_seconds": 121}}, "timeout"),
        (
            {"criteria": [{"name": "sum", "type": "exact", "field": "total"}]},
            "doesn't fit the answer key",
        ),
    ],
)
def test_problems_are_found_before_any_call(
    world: World, changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ConfigError, match=message):
        world.start(config(**changes))
    assert not world.calls
    assert not world.run(lambda _, storage: storage.list_runs())


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"primary_metric": "sum.f1"}, "primary_metric must be one of"),
        ({"primary_metric": "sum.absolute_error", "failed_value": 1}, "own mid"),
        ({"primary_metric": "sum.absolute_error", "mid": 1}, "failed_value is needed"),
        ({"failed_value": 1}, "only for"),
        ({"mid": 10}, "percentage points"),
        ({"criteria": [RUBRIC], "primary_metric": "clear.passed"}, "needs a judge"),
        ({"judge": {"model": "m"}}, "needs a rubric"),
        ({"system_b": {"name": "First", "url": "http://b/"}}, "different names"),
        (
            {"system_b": {"name": "B", "url": "http://b/", "api_key_env": "ANTHROPIC_API_KEY"}},
            "api_key",
        ),
        ({"unknown": 1}, "Extra inputs"),
        ({"system_b": {"name": "a|b", "url": "http://b/"}}, "pattern"),
    ],
)
def test_invalid_configs(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        config(**changes)


def test_numeric_primary_metric_uses_the_failed_value(world: World) -> None:
    world.systems["b"] = lambda case_id, call: 404 if case_id == "c1" else right(case_id, call)
    report = world.report(
        world.start(config(primary_metric="sum.absolute_error", failed_value=80, mid=5))
    )
    assert report["primary"]["mean_b"] == pytest.approx(80 / CASES)
    assert report["primary"]["test"] == "permutation"


# Human labels


def test_labels_hide_the_system_and_the_judge(world: World) -> None:
    world.adapter = JudgeAdapter()
    world.systems["b"] = lambda case_id, call: answer(1) | {"explanation": "=HYPERLINK(1)"}
    run_id = world.start(judged_config())
    text = world.run(lambda engine, _: engine.create_labels(run_id, 50))
    lines = text.splitlines()
    assert len(lines) == 51
    assert lines[0] == "label_id,criterion,question,reference,answer,explanation,score"
    assert "Second" not in text
    assert "Good" not in text
    assert ",=" not in text
    assert ",'=HYPERLINK(1)," in text

    filled = "\n".join([lines[0], *(line + "4" for line in lines[1:])])

    async def load(engine: Engine, content: str) -> int:
        return await engine.import_labels(run_id, content)

    loaded = world.run(lambda engine, _: asyncio.ensure_future(load(engine, filled)))
    assert loaded.result() == 50
    human = next(i for i in world.report(run_id)["agreement"] if "(human)" in i["first"])
    assert human["passed"]["answers"] == 50
    assert human["numeric"]["mean_difference"] == 1

    first = lines[1].split(",")[0]
    calls = latest_calls(world.run(lambda _, storage: storage.read_calls(run_id)))
    for bad in ("a,b\n1,2", f"{lines[0]}\nxyz,,,,,,4", f"{lines[0]}\n{first},,,,,,6"):
        with pytest.raises(LabelError):
            parse(bad, run_id, judged_config(), calls)


def test_report_text_from_outside_can_not_change_the_page() -> None:
    assert _text("<script>x</script> | a\n# b") == "&lt;script>x&lt;/script> \\| a # b"
    assert _text("< 0.001") == "< 0.001"


def test_text_about_the_number_of_cases() -> None:
    def text(needed: int | None, larger: int) -> str:
        data = {
            "verdict": {"cases_needed": needed},
            "cases": {"compared": 450},
            "plan": {"mid": 0.1, "power": 0.8},
            "primary": {"is_rate": True, "cases_for_half_mid": larger},
        }
        return " ".join(_cases_needed(data))

    assert text(None, 0) == ""
    assert "**Cases needed:** 600 in total" in text(600, 2400)
    enough = text(341, 1250)
    assert "had 450 cases. The calculated number was 341" in enough
    assert "with 1250 cases" in enough
    assert "difference of 5.0 points" in enough
    assert "new run with" not in text(100, 400)
