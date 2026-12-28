"""Carries out an evaluation run from start to report.

It sends the cases to both systems, asks the judge, saves every finished
call and writes the report. It can pause a run and resume it without
repeating finished calls.
"""

import asyncio
import logging
import random
import secrets
from collections.abc import Callable, Iterator, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from evaluator import judge
from evaluator.ai.connector import Connector
from evaluator.ai.types import AIReply
from evaluator.analysis import (
    SYSTEMS,
    CallKey,
    analyse,
    call_key,
    is_done,
    latest_calls,
    progress,
    score_calls,
)
from evaluator.budget import Budget, BudgetExceededError, utc_now
from evaluator.config import Settings
from evaluator.contract import SystemRequest, SystemResponse
from evaluator.gateway import Gateway, OpenCall, StepResult
from evaluator.labels import create as create_labels
from evaluator.labels import parse as parse_labels
from evaluator.records import CallRecord, RunManifest, SystemName
from evaluator.report import RunInfo, Status, build_report, to_markdown
from evaluator.run_config import (
    RunConfig,
    check,
    endpoint,
    used_models,
)
from evaluator.stats.estimates import RESAMPLES
from evaluator.stats.verdict import MAX_EXCLUDED_SHARE
from evaluator.storage import Case, CaseSet, CaseStore, RunWriter, StorageError
from evaluator.systems import CallFailedError, JsonClient

logger = logging.getLogger("evaluator.engine")


class EngineError(Exception):
    """The request doesn't fit the state of the run."""


@dataclass(frozen=True)
class CallPlan:
    """Result of a dry run.

    Costs are for real AI, also while fake_ai is true.

    They cover only the calls that this service pays for.
    """

    cases: int
    system_calls: int
    max_ai_calls: int
    max_judge_calls: int
    real_ai_max_cost_microusd: int
    real_ai_max_cost_with_retries_microusd: int
    run_limit_microusd: int
    fake_ai: bool


@dataclass(frozen=True)
class _Task:
    system: SystemName
    case: Case
    repeat: int


@dataclass
class _Run:
    """State of the running evaluation."""

    run_id: str
    config: RunConfig
    cases: CaseSet
    calls: dict[CallKey, CallRecord]
    total: int
    stop_reason: str | None = None
    excluded: set[str] = field(default_factory=set)

    def stop(self, reason: str) -> None:
        if self.stop_reason is None:
            self.stop_reason = reason


class Engine:
    """Runs one evaluation at a time."""

    def __init__(
        self,
        settings: Settings,
        storage: RunWriter,
        case_store: CaseStore,
        connector: Connector,
        budget: Budget,
        gateway: Gateway,
        client: JsonClient,
        clock: Callable[[], datetime] = utc_now,
        resamples: int = RESAMPLES,
    ) -> None:
        """Connect the parts of the service. Nothing runs yet."""
        self._settings = settings
        self._storage = storage
        self._case_store = case_store
        self._connector = connector
        self._budget = budget
        self._gateway = gateway
        self._client = client
        self._clock = clock
        self._resamples = resamples
        self._active: _Run | None = None
        self._errors: dict[str, str] = {}
        self._task: asyncio.Task[None] | None = None

    # Commands

    def plan(self, config: RunConfig) -> CallPlan:
        """Check the config and count the calls, without making any."""
        cases = self._case_store.read(config.case_set)
        check(config, self._settings, self._connector, cases)
        answers = len(cases.cases) * config.repeats
        models = used_models(config)
        steps = self._settings.max_agent_steps
        ai_calls = sum(answers * steps for role in models if role != "judge")
        judge_calls = len(cases.cases) * 2 * len(config.rubrics)
        cost = sum(
            answers * steps * self._connector.max_cost(model)
            for role, model in models.items()
            if role != "judge"
        )
        attempts = self._settings.max_retries + 1
        # A retry of a tested system starts its AI steps again.
        with_retries = cost * attempts * attempts
        if "judge" in models:
            judge_cost = judge_calls * self._connector.max_cost(models["judge"])
            cost += judge_cost
            with_retries += judge_cost * attempts
        return CallPlan(
            cases=len(cases.cases),
            system_calls=answers * 2,
            max_ai_calls=ai_calls,
            max_judge_calls=judge_calls,
            real_ai_max_cost_microusd=cost,
            real_ai_max_cost_with_retries_microusd=with_retries,
            run_limit_microusd=self._run_limit(config),
            fake_ai=self._fake_ai(config),
        )

    def start(self, config: RunConfig) -> str:
        """Start a new run in the background and return its id."""
        self._refuse_if_busy()
        cases = self._case_store.read(config.case_set)
        check(config, self._settings, self._connector, cases)
        run_id = f"{self._clock():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        self._storage.create_run(run_id, self._manifest(config, cases))
        self._begin(run_id, config, cases, [])
        return run_id

    def resume(self, run_id: str) -> None:
        """Continue a stopped run. Finished calls are not repeated."""
        self._refuse_if_busy()
        config = self.read_config(run_id)
        cases = self._case_store.read(config.case_set)
        check(config, self._settings, self._connector, cases)
        calls = self._storage.resume_run(run_id, self._manifest(config, cases))
        latest = latest_calls(calls)
        state = progress(config, cases.cases, latest)
        allowed = MAX_EXCLUDED_SHARE * len(cases.cases)
        report = self._storage.read_report_data(run_id)
        # Without a finished report, resuming at least writes the
        # report.
        complete = report is not None and report["status"] == "finished"
        if complete and not state.unfinished and len(state.excluded) <= allowed:
            raise EngineError(f"Run {run_id} is finished. Start a new run instead")
        self._begin(run_id, config, cases, calls)

    def pause(self, run_id: str) -> None:
        """Stop after the calls that are already on the way."""
        if self._active is None or self._active.run_id != run_id:
            raise EngineError(f"Run {run_id} is not running")
        self._active.stop("Paused by the user.")

    def status(self, run_id: str) -> dict[str, Any]:
        """Return the state of a run and its progress."""
        active = self._active if self._active and self._active.run_id == run_id else None
        if active:
            done = sum(is_done(call) for call in active.calls.values() if call.kind == "system")
            return {
                "status": "running",
                "finished_calls": done,
                "total_calls": active.total,
                "reason": active.stop_reason,
                "cost_usd": self._budget.spent(run_id) / 1_000_000,
            }
        config = self.read_config(run_id)
        calls = latest_calls(self._storage.read_calls(run_id))
        cases = self._storage.read_manifest(run_id).settings["cases"]
        report = self._storage.read_report_data(run_id)
        error = self._errors.get(run_id)
        if error or report is None:
            status, reason = "interrupted", error or "The service stopped during the run."
        else:
            status, reason = report["status"], report["stop_reason"]
        return {
            "status": status,
            "finished_calls": sum(is_done(c) for c in calls.values() if c.kind == "system"),
            "total_calls": cases * config.repeats * 2,
            "reason": reason,
            "cost_usd": self._budget.spent(run_id) / 1_000_000,
        }

    def create_labels(self, run_id: str, answers: int) -> str:
        """Create the file for human labels.

        An existing file is never replaced.
        """
        self._refuse_if_active(run_id)
        existing = self._storage.read_labels(run_id)
        if existing is not None:
            return existing
        config, cases = self._read_inputs(run_id)
        calls = latest_calls(self._storage.read_calls(run_id))
        text = create_labels(run_id, config, cases.cases, calls, answers)
        self._storage.write_labels(run_id, text)
        return text

    async def import_labels(self, run_id: str, text: str) -> int:
        """Save the filled file and write the report again.

        Return the number of labels.
        """
        self._refuse_if_active(run_id)
        config, _ = self._read_inputs(run_id)
        calls = latest_calls(self._storage.read_calls(run_id))
        labels = parse_labels(text, run_id, config, calls)
        report = self._storage.read_report_data(run_id)
        self._storage.write_labels(run_id, text)
        if report:
            await self._write_report(run_id, report["status"], report["stop_reason"])
        return len(labels)

    async def wait(self) -> None:
        """Wait until nothing is running."""
        if self._task:
            await asyncio.shield(self._task)

    async def close(self) -> None:
        """Stop the running evaluation when the service stops."""
        if self._active and self._task:
            self._active.stop("The service was stopped.")
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    # Inside a run

    def _begin(
        self, run_id: str, config: RunConfig, cases: CaseSet, calls: Sequence[CallRecord]
    ) -> None:
        latest = latest_calls(calls)
        # Failures of this service are tried again.
        done = {key: call for key, call in latest.items() if is_done(call)}
        total = len(cases.cases) * config.repeats * 2
        run = _Run(run_id, config, cases, done, total)
        self._budget.limit_run(run_id, self._run_limit(config))
        self._errors.pop(run_id, None)
        self._active = run
        self._task = asyncio.create_task(self._execute(run))

    async def _execute(self, run: _Run) -> None:
        logger.info("Run %s started: %d calls to tested systems", run.run_id, run.total)
        try:
            tasks = iter(_order(run.config, run.cases.cases))
            async with asyncio.TaskGroup() as group:
                for _ in range(run.config.limits.parallel_calls):
                    group.create_task(self._work(run, tasks))
            status: Status = "paused" if run.stop_reason else "finished"
            await self._write_report(run.run_id, status, run.stop_reason)
            logger.info("Run %s %s: %s", run.run_id, status, run.stop_reason or "all calls done")
        except Exception as error:
            logger.exception("Run %s stopped because of an internal error", run.run_id)
            self._errors[run.run_id] = f"Internal error: {type(error).__name__}. See the log."
        finally:
            self._active = None

    async def _work(self, run: _Run, tasks: Iterator[_Task]) -> None:
        # All workers take tasks from the same list.
        for task in tasks:
            if run.stop_reason:
                return
            try:
                await self._answer_and_judge(run, task)
            except BudgetExceededError as error:
                run.stop(f"{error} Raise the limit or wait, then resume the run.")
            except Exception as error:
                # For example a full disk. The type is enough: the text
                # could hold case data.
                logger.exception("Internal error in run %s", run.run_id)
                run.stop(f"Internal error: {type(error).__name__}. See the log of the service.")

    async def _answer_and_judge(self, run: _Run, task: _Task) -> None:
        key: CallKey = ("system", task.system, task.case.case_id, task.repeat, 0)
        call = run.calls.get(key)
        if call is None:
            call = await self._ask_system(run, task)
            self._save(run, call)
        if call.status == "ok" and task.repeat == 0:
            for index in range(len(run.config.rubrics)):
                if ("judge", task.system, task.case.case_id, 0, index) not in run.calls:
                    self._save(run, await self._ask_judge(run, task, call, index))

    async def _ask_system(self, run: _Run, task: _Task) -> CallRecord:
        system = run.config.systems[task.system]
        base = CallRecord(
            kind="system",
            system=task.system,
            case_id=task.case.case_id,
            repeat=task.repeat,
            status="ok",
            attempts=1,
            started_at=self._clock(),
            duration_ms=0,
        )
        body = SystemRequest(
            case_id=task.case.case_id,
            question=task.case.key.question,
            data=task.case.input.data,
        )
        opened = None
        if system.internal_ai:
            opened = OpenCall(
                run.run_id,
                system.internal_ai.model,
                system.internal_ai.prompt_version,
                lambda step, result: self._log_step(run, base, step, result),
            )
        with self._gateway.open(opened) if opened else nullcontext(dict) as new_attempt:
            try:
                posted = await self._client.post(
                    endpoint(system),
                    body,
                    SystemResponse,
                    run.config.limits.timeout_seconds,
                    new_attempt,
                )
            except CallFailedError as error:
                self._raise_budget_problem(opened)
                problem = opened.problem if opened else None
                return base.model_copy(
                    update={
                        "status": "failed",
                        "fault": "service" if problem else "system",
                        "attempts": error.attempts,
                        "duration_ms": error.duration_ms,
                        "error": str(problem or error),
                    }
                )
        self._raise_budget_problem(opened)
        response = posted.value
        update: dict[str, Any] = {
            "attempts": posted.attempts,
            "duration_ms": posted.duration_ms,
            "response": response.model_dump(include={"answer", "explanation"}),
        }
        if opened and opened.problem:
            # The answer was made without the AI answer that this
            # service failed to give.
            update |= {"status": "failed", "fault": "service", "error": str(opened.problem)}
        if response.usage:
            update |= {
                "model": response.usage.model,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "cost_microusd": response.usage.cost_microusd,
            }
        return base.model_copy(update=update)

    @staticmethod
    def _raise_budget_problem(opened: OpenCall | None) -> None:
        if opened and isinstance(opened.problem, BudgetExceededError):
            raise opened.problem

    def _log_step(self, run: _Run, base: CallRecord, step: int, result: StepResult) -> None:
        spent = result.spent
        update: dict[str, Any] = {
            "kind": "ai",
            "step": step,
            "attempts": max(1, spent.attempts),
            "duration_ms": round((self._clock() - base.started_at).total_seconds() * 1000),
            "input_tokens": spent.input_tokens,
            "output_tokens": spent.output_tokens,
            "cost_microusd": spent.cost_microusd,
        }
        if isinstance(result, AIReply):
            update |= {"model": result.model, "response": result.output}
        else:
            update |= {"status": "failed", "error": str(result)}
        self._save(run, base.model_copy(update=update))

    async def _ask_judge(self, run: _Run, task: _Task, call: CallRecord, index: int) -> CallRecord:
        rubric, config = run.config.rubrics[index], run.config.judge
        if config is None or call.response is None:
            raise AssertionError("checked before the run")
        started = self._clock()
        data = judge.make_input(
            rubric,
            task.case.key.question,
            task.case.key.answer,
            call.response["answer"],
            call.response["explanation"],
        )
        update: dict[str, Any]
        try:
            if config.model:
                judged = await judge.judge_with_model(
                    self._connector, run.run_id, config.model, data
                )
            else:
                judged = await judge.judge_with_endpoint(
                    self._client, endpoint(config), data, run.config.limits.timeout_seconds
                )
            spent, cost_known = judged.spent, judged.cost_known
            update = {
                "model": judged.model,
                "response": judged.score.model_dump(include={"score", "reason"}),
            }
        except judge.JudgeFailedError as error:
            spent, cost_known = error.spent, error.cost_known
            update = {"status": "failed", "fault": "service", "error": str(error)}
        if cost_known:
            update |= {
                "input_tokens": spent.input_tokens,
                "output_tokens": spent.output_tokens,
                "cost_microusd": spent.cost_microusd,
            }
        return CallRecord(
            kind="judge",
            system=task.system,
            case_id=task.case.case_id,
            repeat=0,
            step=index,
            attempts=max(1, spent.attempts),
            started_at=started,
            duration_ms=round((self._clock() - started).total_seconds() * 1000),
            **({"status": "ok"} | update),
        )

    def _save(self, run: _Run, call: CallRecord) -> None:
        self._storage.append_call(run.run_id, call)
        log = logger.info if call.status == "ok" else logger.warning
        log(
            "run=%s kind=%s system=%s case=%s repeat=%d step=%d status=%s model=%s tokens=%s/%s "
            "cost_microusd=%s ms=%d error=%s",
            run.run_id,
            call.kind,
            call.system,
            call.case_id,
            call.repeat,
            call.step,
            call.status,
            call.model,
            call.input_tokens,
            call.output_tokens,
            call.cost_microusd,
            call.duration_ms,
            call.error,
        )
        if call.kind == "ai":
            return
        run.calls[call_key(call)] = call
        if call.fault == "service":
            run.excluded.add(call.case_id)
            if len(run.excluded) > MAX_EXCLUDED_SHARE * len(run.cases.cases):
                run.stop(
                    f"This service or the judge failed on {len(run.excluded)} cases, more than "
                    f"{MAX_EXCLUDED_SHARE:.0%}. Last reason: {call.error}. "
                    "Solve the problem, then resume the run."
                )

    # Reports and inputs

    async def _write_report(self, run_id: str, status: Status, reason: str | None) -> None:
        config, cases = self._read_inputs(run_id)
        manifest = self._storage.read_manifest(run_id)
        calls = self._storage.read_calls(run_id)
        latest = latest_calls(calls)
        labels = parse_labels(self._storage.read_labels(run_id), run_id, config, latest)
        saved = {
            (score.criterion, score.system, score.case_id, score.repeat)
            for score in self._storage.read_scores(run_id)
        }
        scores = score_calls(config, cases.cases, latest)
        self._storage.append_scores(
            run_id, [score for key, score in scores.items() if key not in saved]
        )
        # In a thread, so that the API still answers during the
        # calculation.
        result = await asyncio.to_thread(
            analyse, config, cases.cases, calls, labels, self._resamples
        )
        info = RunInfo(run_id, status, reason, self._clock(), manifest, self._families(config))
        data = build_report(info, config, result)
        self._storage.write_report(run_id, data, to_markdown(data))

    def _families(self, config: RunConfig) -> dict[str, str | None]:
        """Model family of each system and the judge, as configured."""
        parts = {**config.systems, "judge": config.judge}
        models = used_models(config)
        return {
            role: self._connector.configured(models[role]).family
            if role in models
            else part.model_family
            for role, part in parts.items()
            if part is not None
        }

    def read_config(self, run_id: str) -> RunConfig:
        """Return the validated config of a saved run."""
        try:
            return RunConfig.model_validate(self._storage.read_manifest(run_id).config)
        except ValidationError:
            raise StorageError(f"Run {run_id} has a config of another version") from None

    def _read_inputs(self, run_id: str) -> tuple[RunConfig, CaseSet]:
        config = self.read_config(run_id)
        cases = self._case_store.read(config.case_set)
        if cases.hash != self._storage.read_manifest(run_id).case_set_hash:
            raise StorageError(f"The case set {config.case_set} has changed since run {run_id}")
        return config, cases

    def _manifest(self, config: RunConfig, cases: CaseSet) -> RunManifest:
        models = used_models(config)
        versions = {
            name: system.internal_ai.prompt_version
            for name, system in config.systems.items()
            if system.internal_ai
        }
        if config.judge and config.judge.model:
            versions["judge"] = judge.PROMPT_VERSION
        settings = self._settings
        return RunManifest(
            created_at=self._clock(),
            seed=config.seed,
            case_set_hash=cases.hash,
            prompt_versions=versions,
            models=models,
            settings={
                "cases": len(cases.cases),
                "models": {
                    name: self._connector.configured(name).model_dump(mode="json")
                    for name in sorted(set(models.values()))
                },
                "max_input_tokens": settings.max_input_tokens,
                "max_output_tokens": settings.max_output_tokens,
                "max_agent_steps": settings.max_agent_steps,
                "max_response_bytes": settings.max_response_bytes,
                "max_retries": settings.max_retries,
            },
            fake_ai=self._fake_ai(config),
            config=config.model_dump(mode="json"),
        )

    def _fake_ai(self, config: RunConfig) -> bool:
        return bool(used_models(config)) and not self._connector.enabled

    def _run_limit(self, config: RunConfig) -> int:
        wanted = int(config.limits.budget_usd * 1_000_000)
        return min(wanted, self._settings.max_cost_per_run_microusd)

    def _refuse_if_busy(self) -> None:
        if self._active:
            raise EngineError(f"Run {self._active.run_id} is still running. Only one can run")

    def _refuse_if_active(self, run_id: str) -> None:
        if self._active and self._active.run_id == run_id:
            raise EngineError(f"Run {run_id} is still running")


def _order(config: RunConfig, cases: Sequence[Case]) -> list[_Task]:
    """Cases and repeats in random order.

    A and B of the same case are next to each other.
    """
    rng = random.Random(config.seed)  # noqa: S311 - not for security
    pairs = [(case, repeat) for case in cases for repeat in range(config.repeats)]
    rng.shuffle(pairs)
    tasks = []
    for case, repeat in pairs:
        systems = list(SYSTEMS)
        rng.shuffle(systems)
        tasks += [_Task(system, case, repeat) for system in systems]
    return tasks


def plan_as_dict(plan: CallPlan) -> dict[str, Any]:
    """Return the dry run as JSON, with costs in USD."""
    data = asdict(plan)
    suffix = "_microusd"
    return {
        key.replace(suffix, "_usd"): value / 1_000_000 if key.endswith(suffix) else value
        for key, value in data.items()
    }
