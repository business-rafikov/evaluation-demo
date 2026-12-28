"""Writes the results of a run as a report for the user.

build_report collects all results as data for report.json. to_markdown
turns the same data into readable text for report.md, so both files
always say the same.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

from evaluator.analysis import SYSTEMS, Analysis, MetricResult, SystemUse
from evaluator.records import CallRecord, RunManifest, ScoreRecord
from evaluator.run_config import RunConfig
from evaluator.stats.verdict import Verdict

type Status = Literal["finished", "paused"]
MAX_ROWS = 50


@dataclass(frozen=True)
class RunInfo:
    """Facts about the run that are not a part of the analysis."""

    run_id: str
    status: Status
    stop_reason: str | None
    written_at: datetime
    manifest: RunManifest
    families: dict[str, str | None]


def build_report(info: RunInfo, config: RunConfig, result: Analysis) -> dict[str, Any]:
    """Collect everything that a report must contain."""
    decision = result.decision
    primary = result.primary
    needed = None
    if decision.verdict == Verdict.NOT_ENOUGH_DATA and primary:
        needed = primary.comparison.cases_needed
    return {
        "run_id": info.run_id,
        "name": config.name,
        "status": info.status,
        "stop_reason": info.stop_reason,
        "created_at": info.manifest.created_at.isoformat(),
        "report_written_at": info.written_at.isoformat(),
        "systems": {name: system.name for name, system in config.systems.items()},
        "case_set": config.case_set,
        "case_set_hash": info.manifest.case_set_hash,
        "seed": config.seed,
        "models": info.manifest.models,
        "prompt_versions": info.manifest.prompt_versions,
        "fake_ai": info.manifest.fake_ai,
        "warnings": _warnings(info, config, result),
        "verdict": {
            "result": decision.verdict.value,
            "rule": decision.rule,
            "notes": list(decision.notes),
            "cases_needed": needed,
            "limitations": _limitations(config, result),
        },
        "plan": asdict(result.plan),
        "primary": _metric(primary) if primary else None,
        "secondary": [_metric(item) for item in result.secondary],
        "sets": [asdict(item) for item in result.sets],
        "agreement": [asdict(item) for item in result.agreement],
        "use": {name: _use(use) for name, use in result.use.items()},
        "judge_cost_usd": _usd(result.judge_cost_microusd),
        "cases": {
            "planned": result.plan.planned_cases,
            "compared": primary.comparison.cases if primary else 0,
            "unfinished": len(result.progress.unfinished),
        },
        "failed": [
            *(_failed(item) for item in result.failures),
            *(_failed(item) for item in result.unscorable),
        ],
        "excluded": [
            {"case_id": case_id, "reason": reason}
            for case_id, reason in result.progress.excluded.items()
        ],
    }


def _metric(item: MetricResult) -> dict[str, Any]:
    comparison = asdict(item.comparison)
    return {
        "metric": item.metric.name,
        "is_rate": item.metric.is_rate,
        "higher_is_better": item.metric.higher_is_better,
        **comparison,
        "p_holm": item.p_holm,
    }


def _failed(item: CallRecord | ScoreRecord) -> dict[str, Any]:
    return {
        "system": item.system,
        "case_id": item.case_id,
        "repeat": item.repeat,
        "reason": item.error,
    }


def _use(use: SystemUse) -> dict[str, Any]:
    data = asdict(use)
    cost = data.pop("cost_microusd")
    return data | {"cost_usd": _usd(cost)}


def _usd(cost: int | None) -> float | str:
    return "unknown" if cost is None else cost / 1_000_000


def _warnings(info: RunInfo, config: RunConfig, result: Analysis) -> list[str]:
    warnings = []
    if info.status == "paused":
        warnings.append(f"The run is not complete. {info.stop_reason}")
    if info.manifest.fake_ai:
        warnings.append(
            "FAKE AI: the AI answers in this run are meaningless test data. "
            "The results say nothing about a real AI system."
        )
    judge = info.families.get("judge")
    if judge:
        same = [
            config.systems[name].name
            for name in SYSTEMS
            if (info.families.get(name) or "").lower() == judge.lower()
        ]
        if same:
            warnings.append(
                f"The judge and {' and '.join(same)} use the same model family ({judge}). "
                "The judge may prefer answers of its own family."
            )
    unknown = [config.systems[name].name for name in SYSTEMS if not info.families.get(name)]
    if config.judge and unknown:
        warnings.append(
            f"The model family of {' and '.join(unknown)} is not given, so it can't be compared "
            "with the judge."
        )
    if result.unscorable:
        warnings.append(
            f"{len(result.unscorable)} answers did not have the requested form. "
            "They count as failed."
        )
    return warnings


def _limitations(config: RunConfig, result: Analysis) -> list[str]:
    items = [
        "The verdict covers only the primary metric on this case set. It doesn't cover cost, "
        "speed or other kinds of cases.",
    ]
    if result.plan.repeats > 1:
        items.append("Repeats of a case are averaged. They don't count as more data.")
    if config.repeats == 1:
        items.append("With one repeat, the report can't show how much the answers vary.")
    if config.rubrics:
        items.append(
            "The judge is an AI system. Trust its scores only as far as they agree with human "
            "scores."
        )
    if config.system_a.url == config.system_b.url:
        items.append("Both systems have the same address.")
    return items


# Markdown


def to_markdown(data: dict[str, Any]) -> str:
    """Write the report for people."""
    names = data["systems"]
    parts = [
        f"# {data['name']}",
        f"**A:** {names['A']}, **B:** {names['B']}. Run `{data['run_id']}`, "
        f"case set `{data['case_set']}`, {data['status']}.",
        *(f"> **Warning:** {_text(warning)}" for warning in data["warnings"]),
        *_verdict(data),
        *_primary(data),
        *_secondary(data),
        *_sets(data),
        *_agreement(data),
        *_cost_and_speed(data),
        *_problems(data),
        *_details(data),
    ]
    return "\n\n".join(parts) + "\n"


def _verdict(data: dict[str, Any]) -> Iterable[str]:
    verdict = data["verdict"]
    result = verdict["result"]
    for name in SYSTEMS:
        if result == f"{name} BETTER":
            result += f" ({data['systems'][name]})"
    yield f"## Verdict: {result}"
    yield f"**Rule:** {verdict['rule']}"
    yield from verdict["notes"]
    yield from _cases_needed(data)
    yield "**Limitations**"
    yield "\n".join(f"- {item}" for item in verdict["limitations"])


def _cases_needed(data: dict[str, Any]) -> Iterable[str]:
    """Only for NOT ENOUGH DATA. A larger test is always a new run."""
    needed, compared = data["verdict"]["cases_needed"], data["cases"]["compared"]
    if needed is None:
        return
    if needed > compared:
        yield (
            f"**Cases needed:** {needed} in total, in a new run with the number fixed in advance. "
            "Don't add cases to this run."
        )
        return
    plan, rate = data["plan"], data["primary"]["is_rate"]
    mid, half = (_difference(value, rate).lstrip("+") for value in (plan["mid"], plan["mid"] / 2))
    yield (
        f"**Cases:** This run had {compared} cases. The calculated number was {needed}, which "
        f"gives a chance of about {plan['power']:.0%} for a decision if the real difference is 0 "
        f"or {mid}. This run still gave no decision, which can happen by chance or when the real "
        f"difference is between 0 and {mid}."
    )
    larger = data["primary"]["cases_for_half_mid"]
    if larger > compared:
        yield (
            f"**For a clearer answer:** start a new run with {larger} cases, fixed in advance. "
            f"That is enough to detect a difference of {half}, half of the MID. Don't add cases "
            "to this run."
        )


def _primary(data: dict[str, Any]) -> Iterable[str]:
    item, plan = data["primary"], data["plan"]
    yield f"## Primary metric{': `' + item['metric'] + '`' if item else ''}"
    if item is None:
        yield "There are no finished cases."
        return
    rate = item["is_rate"]
    yield _table(
        ["", "Pass rate" if rate else "Mean", "95% confidence interval", "Method"],
        [
            [
                f"{name}: {data['systems'][name]}",
                _value(item[f"mean_{key}"], rate),
                _interval(item[f"interval_{key}"], rate),
                item[f"interval_{key}"]["method"],
            ]
            for name, key in (("A", "a"), ("B", "b"))
        ],
    )
    test = {"mcnemar": "exact McNemar test", "permutation": "paired permutation test"}
    better = "Higher" if item["higher_is_better"] else "Lower"
    yield "\n".join(
        [
            f"- **Difference (B - A):** {_difference(item['difference'], rate)}",
            f"- 95% confidence interval: {_interval(item['interval_95'], rate, sign=True)}",
            f"- 90% confidence interval: {_interval(item['interval_90'], rate, sign=True)}",
            f"- p-value: {_p(item['p_value'])} ({test[item['test']]})",
            f"- Minimum important difference: {_difference(plan['mid'], rate).lstrip('+')}",
            f"- Cases compared: {item['cases']} of {data['cases']['planned']}, "
            f"{plan['repeats']} repeat(s) each",
            f"- {better} is better",
        ]
    )


def _secondary(data: dict[str, Any]) -> Iterable[str]:
    if not data["secondary"]:
        return
    yield "## Secondary metrics"
    level = data["plan"]["significance_level"]
    yield (
        "These metrics show in more detail where the systems differ. They never change the "
        "verdict: only the primary metric decides it."
    )
    yield "\n".join(
        [
            "- **Better:** whether a higher or a lower value is good.",
            "- **B - A:** the difference between the systems. "
            "The 95% interval is its likely range.",
            "- **p:** how likely a difference at least this large would be if both systems were "
            f"equal. At {level:g} or below, luck alone is an unlikely explanation.",
            "- **Correction of p:** the more metrics are compared, the more likely one of them "
            "looks different only by luck. The Holm correction raises the p-values to allow for "
            "this. The intervals are not corrected, so trust p if the two disagree.",
            "- **Cases:** how many cases could be compared for this metric.",
        ]
    )
    rows = []
    for item in data["secondary"]:
        rate = item["is_rate"]
        rows.append(
            [
                f"`{item['metric']}`",
                "higher" if item["higher_is_better"] else "lower",
                _value(item["mean_a"], rate),
                _value(item["mean_b"], rate),
                _difference(item["difference"], rate),
                _interval(item["interval_95"], rate, sign=True),
                _p(item["p_holm"]),
                str(item["cases"]),
            ]
        )
    yield _table(["Metric", "Better", "A", "B", "B - A", "95% interval", "p", "Cases"], rows)


def _sets(data: dict[str, Any]) -> Iterable[str]:
    if not data["sets"]:
        return
    yield "## All reported items together"
    yield _table(
        ["Criterion", "System", "Precision", "Recall", "F1", "Clean cases with a false alarm"],
        [
            [
                f"`{item['criterion']}`",
                item["system"],
                *(_optional(item[key]) for key in ("precision", "recall", "f1")),
                f"{item['clean_with_false_alarm']} of {item['clean_answers']} answers",
            ]
            for item in data["sets"]
        ],
    )


def _agreement(data: dict[str, Any]) -> Iterable[str]:
    yield "## Agreement between scores"
    if not data["agreement"]:
        yield "There are no judge scores to compare."
        return
    rows = []
    for item in data["agreement"]:
        passed, numeric = item["passed"], item["numeric"]
        rows.append(
            [
                f"{item['first']} and {item['second']}",
                str(passed["answers"]),
                f"{passed['raw']:.1%}",
                _optional(passed["kappa"]),
                _optional(item["weighted_kappa"]) if numeric else "-",
                _optional(numeric["spearman"]) if numeric else "-",
                f"{numeric['mean_difference']:+.2f}" if numeric else "-",
            ]
        )
    yield _table(
        [
            "Scores",
            "Answers",
            "Same pass/fail",
            "Cohen's kappa",
            "Weighted kappa",
            "Spearman",
            "Mean difference",
        ],
        rows,
    )
    if not any("(human)" in item["first"] for item in data["agreement"]):
        yield "There are no human labels yet."


def _cost_and_speed(data: dict[str, Any]) -> Iterable[str]:
    yield "## Cost and speed"
    rows = []
    for name in SYSTEMS:
        use = data["use"][name]
        rows.append(
            [
                f"{name}: {data['systems'][name]}",
                str(use["calls"]),
                _cost(use["cost_usd"]),
                _tokens(use),
                _seconds(use["median_ms"]),
                _seconds(use["p95_ms"]),
            ]
        )
    yield _table(
        ["System", "Calls", "Cost", "Tokens in / out", "Median time", "95th percentile"], rows
    )
    yield (
        f"Judge: {_cost(data['judge_cost_usd'])}. The time is that of the last attempt of each "
        "call. Costs of external systems are what they report."
    )
    coverage = [
        [f"`{metric}`", name, f"{value:.1%}"]
        for name in SYSTEMS
        for metric, value in data["use"][name]["coverage"].items()
    ]
    if coverage:
        yield "Share of real values inside the intervals of the system:"
        yield _table(["Interval", "System", "Coverage"], coverage)


def _problems(data: dict[str, Any]) -> Iterable[str]:
    yield "## Failed and excluded cases"
    failed, excluded = data["failed"], data["excluded"]
    yield (
        f"{len(failed)} failed answers (they count against the system), {len(excluded)} excluded "
        f"cases (left out for both systems), {data['cases']['unfinished']} unfinished cases."
    )
    if failed:
        yield _table(
            ["System", "Case", "Repeat", "Reason"],
            [
                [item["system"], item["case_id"], str(item["repeat"] + 1), item["reason"]]
                for item in failed[:MAX_ROWS]
            ],
        )
    if excluded:
        yield _table(
            ["Excluded case", "Reason"],
            [[item["case_id"], item["reason"]] for item in excluded[:MAX_ROWS]],
        )
    if max(len(failed), len(excluded)) > MAX_ROWS:
        yield f"Only the first {MAX_ROWS} are shown. All of them are in the JSON report."


def _details(data: dict[str, Any]) -> Iterable[str]:
    plan = data["plan"]
    yield "## How to repeat this run"
    lines = [
        f"- Case set hash: `{data['case_set_hash']}`",
        f"- Seed: {data['seed']}",
        f"- Significance level {plan['significance_level']:g}, target power {plan['power']:g}",
    ]
    fake = " (replaced by fake AI in this run)" if data["fake_ai"] else ""
    lines += [f"- Model of {role}: `{model}`{fake}" for role, model in data["models"].items()]
    lines += [
        f"- Prompt version of {role}: `{version}`"
        for role, version in data["prompt_versions"].items()
    ]
    yield "\n".join(lines)


def _table(head: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = [head, ["---"] * len(head), *([_text(cell) for cell in row] for row in rows)]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def _text(value: str) -> str:
    # Error texts can come from outside, so they must not change the
    # page.
    clean = " ".join(str(value).split())[:300]
    # "< 0.001" stays readable, but HTML tags don't work.
    return re.sub(r"<(?=\S)", "&lt;", clean.replace("|", "\\|"))


def _value(value: float, rate: bool) -> str:
    return f"{value:.1%}" if rate else f"{value:.4g}"


def _difference(value: float, rate: bool) -> str:
    return f"{value * 100:+.1f} points" if rate else f"{value:+.4g}"


def _interval(values: dict[str, Any], rate: bool, *, sign: bool = False) -> str:
    show = _difference if sign else _value
    return f"{show(values['low'], rate)} to {show(values['high'], rate)}"


def _optional(value: float | None) -> str:
    return "not defined" if value is None else f"{value:.2f}"


def _p(value: float) -> str:
    return "< 0.001" if value < 0.001 else f"{value:.3f}"


def _cost(value: float | str) -> str:
    return value if isinstance(value, str) else f"${value:.4f}"


def _tokens(use: dict[str, Any]) -> str:
    if use["input_tokens"] is None:
        return "unknown"
    return f"{use['input_tokens']:,} / {use['output_tokens']:,}"


def _seconds(value: float | None) -> str:
    return "-" if value is None else f"{value / 1000:.2f} s"
