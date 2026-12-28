"""Turns the finished calls of a run into results.

It scores the answers, compares the two systems, gets the verdict and
adds cost, speed and agreement between scores. report.py then writes the
results as a report. It only calculates: no file or network access.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from evaluator.records import CallRecord, ScoreRecord, SystemName
from evaluator.run_config import DEFAULT_RATE_MID, Metric, RunConfig
from evaluator.scoring.automatic import AnswerError, score_answer
from evaluator.scoring.criteria import Rubric, SetMatch
from evaluator.stats.agreement import (
    NumericAgreement,
    PassAgreement,
    numeric_agreement,
    pass_agreement,
    weighted_kappa,
)
from evaluator.stats.estimates import RESAMPLES, PairedScores, holm
from evaluator.stats.verdict import Comparison, Decision, Plan, choose_test, compare, decide
from evaluator.storage import Case

SYSTEMS: tuple[SystemName, SystemName] = ("A", "B")

type CallKey = tuple[str, SystemName, str, int, int]
type ScoreKey = tuple[str, SystemName, str, int]


def call_key(call: CallRecord) -> CallKey:
    """Identify one call of a run."""
    return (call.kind, call.system, call.case_id, call.repeat, call.step)


def latest_calls(calls: Iterable[CallRecord]) -> dict[CallKey, CallRecord]:
    """Return one record per system and judge call.

    A later record replaces an earlier one.
    """
    return {call_key(call): call for call in calls if call.kind != "ai"}


def is_done(call: CallRecord | None) -> bool:
    """Tell if a call has a final result.

    Failures of this service are tried again on resume.
    """
    return call is not None and call.fault != "service"


@dataclass(frozen=True)
class Progress:
    """Which cases can be used."""

    excluded: dict[str, str]
    unfinished: frozenset[str]


def progress(
    config: RunConfig, cases: Sequence[Case], calls: dict[CallKey, CallRecord]
) -> Progress:
    """Find the excluded and the unfinished cases."""
    excluded: dict[str, str] = {}
    unfinished = set()
    for case in cases:
        for call in _expected(config, case.case_id, calls):
            if call is None:
                unfinished.add(case.case_id)
            elif call.fault == "service":
                who = "Judge" if call.kind == "judge" else "Evaluation service"
                excluded[case.case_id] = f"{who}: {call.error}"
    return Progress(excluded, frozenset(unfinished - set(excluded)))


def _expected(
    config: RunConfig, case_id: str, calls: dict[CallKey, CallRecord]
) -> Iterable[CallRecord | None]:
    for system in SYSTEMS:
        for repeat in range(config.repeats):
            yield calls.get(("system", system, case_id, repeat, 0))
        first = calls.get(("system", system, case_id, 0, 0))
        if first is not None and first.status == "ok":
            for index in range(len(config.rubrics)):
                yield calls.get(("judge", system, case_id, 0, index))


def score_calls(
    config: RunConfig, cases: Sequence[Case], calls: dict[CallKey, CallRecord]
) -> dict[ScoreKey, ScoreRecord]:
    """Score every finished answer. A failed answer never passes."""
    keys = {case.case_id: case.key.answer for case in cases}
    scores: dict[ScoreKey, ScoreRecord] = {}
    for call in calls.values():
        if call.kind != "system" or call.fault == "service":
            continue
        for criterion in config.criteria:
            is_rubric = isinstance(criterion, Rubric)
            if is_rubric and call.repeat > 0:
                continue
            base = ScoreRecord(
                source="judge" if is_rubric else "automatic",
                criterion=criterion.name,
                system=call.system,
                case_id=call.case_id,
                repeat=call.repeat,
                metrics={},
                passed=False,
                error=call.error,
            )
            if call.status == "failed":
                score = base
            elif isinstance(criterion, Rubric):
                index = config.rubrics.index(criterion)
                judged = calls.get(("judge", call.system, call.case_id, 0, index))
                if judged is None or judged.status != "ok" or judged.response is None:
                    continue
                value = int(judged.response["score"])
                score = base.model_copy(
                    update={
                        "metrics": {"score": float(value)},
                        "passed": value >= criterion.min_score,
                    }
                )
            else:
                answer = (call.response or {})["answer"]
                try:
                    result = score_answer(criterion, answer, keys[call.case_id])
                    score = base.model_copy(
                        update={"metrics": result.metrics, "passed": result.passed}
                    )
                except AnswerError as error:
                    score = base.model_copy(update={"error": str(error)})
            scores[criterion.name, call.system, call.case_id, call.repeat] = score
    return scores


@dataclass(frozen=True)
class MetricResult:
    """Comparison of one metric.

    p_holm is None for the primary metric.
    """

    metric: Metric
    comparison: Comparison
    p_holm: float | None = None


@dataclass(frozen=True)
class SetResult:
    """Results of a set criterion over all answers together.

    Includes the false alarms on clean cases.
    """

    criterion: str
    system: SystemName
    precision: float | None
    recall: float | None
    f1: float | None
    clean_answers: int
    clean_with_false_alarm: int


@dataclass(frozen=True)
class AgreementResult:
    """Agreement of two sources of scores."""

    first: str
    second: str
    passed: PassAgreement
    weighted_kappa: float | None = None
    numeric: NumericAgreement | None = None


@dataclass(frozen=True)
class SystemUse:
    """Cost and speed of one system.

    cost_microusd is None if any cost is unknown.
    """

    calls: int
    failed: int
    cost_microusd: int | None
    known_costs: int
    input_tokens: int | None
    output_tokens: int | None
    median_ms: float | None
    p95_ms: float | None
    coverage: dict[str, float]


@dataclass(frozen=True)
class Analysis:
    """Everything that the report shows."""

    plan: Plan
    decision: Decision
    primary: MetricResult | None
    secondary: tuple[MetricResult, ...]
    sets: tuple[SetResult, ...]
    agreement: tuple[AgreementResult, ...]
    use: dict[SystemName, SystemUse]
    judge_cost_microusd: int | None
    failures: tuple[CallRecord, ...]
    unscorable: tuple[ScoreRecord, ...]
    progress: Progress


def make_plan(config: RunConfig, cases: Sequence[Case]) -> Plan:
    """Fix the test before the run."""
    metric = config.primary()
    return Plan(
        test=choose_test(
            is_rate=metric.is_rate,
            repeats=metric.repeats,
            one_case_per_company=len({case.key.company for case in cases}) == len(cases),
        ),
        is_rate=metric.is_rate,
        higher_is_better=metric.higher_is_better,
        repeats=metric.repeats,
        mid=config.mid if config.mid is not None else DEFAULT_RATE_MID,
        significance_level=config.significance_level,
        power=config.power,
        planned_cases=len(cases),
    )


def analyse(
    config: RunConfig,
    cases: Sequence[Case],
    all_calls: Sequence[CallRecord],
    labels: dict[ScoreKey, int],
    resamples: int = RESAMPLES,
) -> Analysis:
    """Compare both systems.

    The same calls always give the same result.
    """
    calls = latest_calls(all_calls)
    state = progress(config, cases, calls)
    scores = score_calls(config, cases, calls)
    usable = [
        case
        for case in cases
        if case.case_id not in state.excluded and case.case_id not in state.unfinished
    ]
    plan = make_plan(config, cases)
    # Every metric has its own random numbers, so that adding one
    # doesn't change the others.
    metrics = config.metrics()
    children = np.random.SeedSequence(config.seed).spawn(len(metrics))
    seeds = {metric.name: child for metric, child in zip(metrics, children, strict=True)}

    def result(metric: Metric) -> MetricResult | None:
        failed = config.failed_value if metric.name == config.primary_metric else None
        paired = _paired(metric, usable, scores, failed)
        if paired is None:
            return None
        test = choose_test(
            is_rate=metric.is_rate,
            repeats=metric.repeats,
            one_case_per_company=len(set(paired.group)) == paired.cases,
        )
        own = replace(
            plan,
            is_rate=metric.is_rate,
            higher_is_better=metric.higher_is_better,
            repeats=metric.repeats,
            test=plan.test if metric.name == config.primary_metric else test,
        )
        return MetricResult(
            metric, compare(paired, own, np.random.default_rng(seeds[metric.name]), resamples)
        )

    primary = result(config.primary())
    others = [result(metric) for metric in metrics if metric.name != config.primary_metric]
    secondary = [item for item in others if item is not None]
    corrected = holm([item.comparison.p_value for item in secondary])
    usable_ids = {case.case_id for case in usable}
    system_calls = [call for call in calls.values() if call.kind == "system"]
    return Analysis(
        plan=plan,
        decision=decide(
            primary.comparison if primary else None,
            plan,
            len(state.excluded),
            len(state.unfinished),
        ),
        primary=primary,
        secondary=tuple(
            replace(item, p_holm=value) for item, value in zip(secondary, corrected, strict=True)
        ),
        sets=tuple(_set_results(config, usable, scores)),
        agreement=tuple(_agreement(config, scores, usable_ids, labels)),
        use={
            name: _use(name, config, system_calls, all_calls, scores, usable_ids)
            for name in SYSTEMS
        },
        judge_cost_microusd=_judge_cost(config, all_calls),
        failures=tuple(call for call in system_calls if call.fault == "system"),
        unscorable=tuple(
            score
            for key, score in scores.items()
            if score.error and calls["system", key[1], key[2], key[3], 0].status == "ok"
        ),
        progress=state,
    )


def _is_clean(metric: Metric, case: Case) -> bool:
    """Tell if the metric is not defined because nothing is correct.

    This applies to precision, recall and F1.
    """
    criterion = metric.criterion
    return (
        isinstance(criterion, SetMatch)
        and not metric.is_rate
        and not case.key.answer[criterion.field]
    )


def _paired(
    metric: Metric,
    cases: Sequence[Case],
    scores: dict[ScoreKey, ScoreRecord],
    failed_value: float | None,
) -> PairedScores | None:
    if metric.higher_is_better:
        failed_value = 1.0 if isinstance(metric.criterion, Rubric) and not metric.is_rate else 0.0

    def mean(system: SystemName, case_id: str) -> float | None:
        values = []
        for repeat in range(metric.repeats):
            score = scores[metric.criterion.name, system, case_id, repeat]
            value = (
                float(bool(score.passed)) if metric.is_rate else score.metrics.get(metric.field)
            )
            if value is None:
                value = failed_value
            if value is None:
                return None
            values.append(value)
        return sum(values) / len(values)

    rows = []
    for case in cases:
        if _is_clean(metric, case):
            continue
        a, b = mean("A", case.case_id), mean("B", case.case_id)
        if a is not None and b is not None:
            rows.append((a, b, case.key.company))
    if not rows:
        return None
    return PairedScores(
        np.array([row[0] for row in rows], dtype=np.float64),
        np.array([row[1] for row in rows], dtype=np.float64),
        [row[2] for row in rows],
    )


def _set_results(
    config: RunConfig, cases: Sequence[Case], scores: dict[ScoreKey, ScoreRecord]
) -> Iterable[SetResult]:
    for criterion in config.criteria:
        if not isinstance(criterion, SetMatch):
            continue
        for system in SYSTEMS:
            found = false_alarms = missed = 0.0
            clean = clean_wrong = 0
            for case in cases:
                correct = case.key.answer[criterion.field]
                for repeat in range(config.repeats):
                    metrics = scores[criterion.name, system, case.case_id, repeat].metrics
                    # A failed answer found nothing.
                    found += metrics.get("found", 0)
                    false_alarms += metrics.get("false_alarms", 0)
                    missed += metrics.get("missed", len(correct))
                    if not correct:
                        clean += 1
                        clean_wrong += metrics.get("false_alarms", 0) > 0
            yield SetResult(
                criterion.name,
                system,
                _share(found, found + false_alarms),
                _share(found, found + missed),
                _share(2 * found, 2 * found + false_alarms + missed),
                clean,
                clean_wrong,
            )


def _share(part: float, total: float) -> float | None:
    return part / total if total else None


def _agreement(
    config: RunConfig,
    scores: dict[ScoreKey, ScoreRecord],
    usable: set[str],
    labels: dict[ScoreKey, int],
) -> Iterable[AgreementResult]:
    for rubric in config.rubrics:
        judged = {
            key: score
            for key, score in scores.items()
            if key[0] == rubric.name and key[2] in usable and score.metrics
        }
        for criterion in config.criteria:
            if isinstance(criterion, Rubric) or not judged:
                continue
            first = [bool(scores[criterion.name, *key[1:]].passed) for key in judged]
            second = [bool(score.passed) for score in judged.values()]
            yield AgreementResult(
                f"{criterion.name} (automatic)",
                f"{rubric.name} (judge)",
                pass_agreement(first, second),
            )
        common = [key for key in judged if key in labels]
        if common:
            human = [labels[key] for key in common]
            judge = [int(judged[key].metrics["score"]) for key in common]
            yield AgreementResult(
                f"{rubric.name} (human)",
                f"{rubric.name} (judge)",
                pass_agreement(
                    [value >= rubric.min_score for value in human],
                    [value >= rubric.min_score for value in judge],
                ),
                weighted_kappa(human, judge, range(1, rubric.scale + 1)),
                numeric_agreement(human, judge),
            )


def _use(
    name: SystemName,
    config: RunConfig,
    system_calls: Sequence[CallRecord],
    all_calls: Sequence[CallRecord],
    scores: dict[ScoreKey, ScoreRecord],
    usable: set[str],
) -> SystemUse:
    calls = [call for call in system_calls if call.system == name]
    if config.systems[name].internal_ai:
        # This service paid for these calls, so it knows the exact cost.
        steps = [call for call in all_calls if call.kind == "ai" and call.system == name]
        costs = [call.cost_microusd or 0 for call in steps]
        tokens_in = [call.input_tokens or 0 for call in steps]
        tokens_out = [call.output_tokens or 0 for call in steps]
        known = len(calls)
    else:
        costs = [call.cost_microusd for call in calls if call.cost_microusd is not None]
        tokens_in = [call.input_tokens for call in calls if call.input_tokens is not None]
        tokens_out = [call.output_tokens for call in calls if call.output_tokens is not None]
        known = len(costs)
    complete = known == len(calls) > 0
    times = [call.duration_ms for call in calls if call.fault != "service"]
    coverage: dict[str, list[float]] = defaultdict(list)
    for key, score in scores.items():
        if key[1] == name and key[2] in usable:
            for metric, value in score.metrics.items():
                if metric.endswith("_coverage"):
                    coverage[f"{key[0]}.{metric}"].append(value)
    return SystemUse(
        calls=len(calls),
        failed=sum(call.fault == "system" for call in calls),
        cost_microusd=sum(costs) if complete else None,
        known_costs=known,
        input_tokens=sum(tokens_in) if complete else None,
        output_tokens=sum(tokens_out) if complete else None,
        median_ms=float(np.median(times)) if times else None,
        p95_ms=float(np.percentile(times, 95)) if times else None,
        coverage={metric: float(np.mean(values)) for metric, values in coverage.items()},
    )


def _judge_cost(config: RunConfig, all_calls: Sequence[CallRecord]) -> int | None:
    if config.judge is None:
        return 0
    costs = [call.cost_microusd for call in all_calls if call.kind == "judge"]
    known = [cost for cost in costs if cost is not None]
    return sum(known) if len(known) == len(costs) else None
