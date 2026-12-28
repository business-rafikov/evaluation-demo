"""Creates and reads the file in which a person scores answers.

These human scores show if the AI judge can be trusted. The file hides
which system wrote the answer and what the judge gave.
"""

import csv
import hashlib
import io
import random
from collections.abc import Sequence

from evaluator.analysis import CallKey, ScoreKey
from evaluator.jsontext import to_json
from evaluator.records import CallRecord
from evaluator.run_config import RunConfig
from evaluator.storage import Case

COLUMNS = ("label_id", "criterion", "question", "reference", "answer", "explanation", "score")


class LabelError(ValueError):
    """The label file can't be used."""


def _label_id(run_id: str, key: ScoreKey) -> str:
    text = "|".join([run_id, *map(str, key)])
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _judged(config: RunConfig, calls: dict[CallKey, CallRecord]) -> list[ScoreKey]:
    return [
        (rubric.name, call.system, call.case_id, 0)
        for index, rubric in enumerate(config.rubrics)
        for call in calls.values()
        if call.kind == "judge" and call.step == index and call.status == "ok"
    ]


def create(
    run_id: str,
    config: RunConfig,
    cases: Sequence[Case],
    calls: dict[CallKey, CallRecord],
    answers: int,
) -> str:
    """Return a CSV file with randomly chosen answers.

    A person fills in the score.
    """
    keys = sorted(_judged(config, calls))
    if len(keys) < answers:
        raise LabelError(f"The run has only {len(keys)} judged answers")
    # Both systems and all criteria are mixed at random.
    rng = random.Random(f"{run_id}|labels")  # noqa: S311 - not for security
    chosen = rng.sample(keys, answers)
    by_id = {case.case_id: case for case in cases}
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(COLUMNS)
    for key in chosen:
        rubric, system, case_id, repeat = key
        response = calls["system", system, case_id, repeat, 0].response or {}
        case = by_id[case_id]
        cells = [
            _label_id(run_id, key),
            rubric,
            case.key.question,
            to_json(case.key.answer),
            to_json(response["answer"]),
            response["explanation"],
            "",
        ]
        writer.writerow([_safe_cell(cell) for cell in cells])
    return text.getvalue()


def parse(
    text: str | None, run_id: str, config: RunConfig, calls: dict[CallKey, CallRecord]
) -> dict[ScoreKey, int]:
    """Read the filled file. Rows without a score are skipped."""
    if text is None:
        return {}
    known = {_label_id(run_id, key): key for key in _judged(config, calls)}
    scales = {rubric.name: rubric.scale for rubric in config.rubrics}
    # Excel adds an invisible mark at the start of the file.
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    if not {"label_id", "score"} <= set(reader.fieldnames or ()):
        raise LabelError("The file needs the columns label_id and score, separated by commas")
    labels: dict[ScoreKey, int] = {}
    for number, row in enumerate(reader, start=1):
        value = (row["score"] or "").strip()
        if not value:
            continue
        key = known.get((row["label_id"] or "").strip())
        if key is None:
            raise LabelError(f"Row {number}: unknown label_id")
        if key in labels:
            raise LabelError(f"Row {number}: this label_id is repeated")
        if not value.isdecimal() or not 1 <= int(value) <= scales[key[0]]:
            raise LabelError(f"Row {number}: the score must be 1 to {scales[key[0]]}")
        labels[key] = int(value)
    return labels


def _safe_cell(text: str) -> str:
    # A spreadsheet would run a cell that starts like this as a formula.
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
