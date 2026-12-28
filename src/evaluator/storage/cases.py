"""Reads and writes the test cases.

Each case has two parts: the input data in dataset/, and the question
with the correct answer in evaluation/. This file puts them together.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluator.storage.errors import StorageError

# Example: anomalies/development. The pattern keeps the path inside the
# two folders.
NAME = re.compile(r"[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*")


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class CaseInput(_Line):
    """Data that the tested systems may see."""

    data: dict[str, Any]


class CaseKey(_Line):
    """Question and secret answer key.

    The company groups dependent cases.
    """

    company: str
    question: str
    answer: dict[str, Any]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Case:
    """One case with its input and key."""

    input: CaseInput
    key: CaseKey

    @property
    def case_id(self) -> str:
        """Id of the case."""
        return self.key.case_id


@dataclass(frozen=True)
class CaseSet:
    """All cases of one set and the hash of both files."""

    name: str
    cases: tuple[Case, ...]
    hash: str


class CaseStore:
    """Reads case sets, and writes them for the generator."""

    def __init__(self, dataset: Path, evaluation: Path) -> None:
        """Use one folder for inputs and one for answer keys."""
        self._dataset = dataset
        self._evaluation = evaluation

    def read(self, name: str) -> CaseSet:
        """Read a case set and check that inputs and keys match."""
        input_path, key_path = self._paths(name)
        inputs = _read(input_path, CaseInput)
        keys = _read(key_path, CaseKey)
        ids = [item.case_id for item in inputs]
        if ids != [key.case_id for key in keys]:
            raise StorageError(f"Case set {name}: inputs and answer keys don't match")
        if not ids or len(set(ids)) != len(ids):
            raise StorageError(f"Case set {name}: it is empty or has repeated case ids")
        digest = hashlib.sha256()
        for path in (input_path, key_path):
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        cases = tuple(Case(item, key) for item, key in zip(inputs, keys, strict=True))
        return CaseSet(name, cases, digest.hexdigest())

    def write(self, name: str, cases: Sequence[Case]) -> None:
        """Save a generated case set."""
        input_path, key_path = self._paths(name)
        for path, lines in (
            (input_path, [case.input.model_dump_json() for case in cases]),
            (key_path, [case.key.model_dump_json() for case in cases]),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")

    def _paths(self, name: str) -> tuple[Path, Path]:
        if not NAME.fullmatch(name):
            raise StorageError("Invalid case set name. Example: anomalies/development")
        return self._dataset / f"{name}.jsonl", self._evaluation / f"{name}.jsonl"


def _read[T: BaseModel](path: Path, model: type[T]) -> list[T]:
    try:
        lines = path.read_bytes().splitlines()
    except FileNotFoundError:
        raise StorageError(f"Case set file {path.name} not found in {path.parent}") from None
    result = []
    for number, line in enumerate(lines, start=1):
        try:
            result.append(model.model_validate_json(line))
        except ValidationError:
            # Without details: the message could contain a part of the
            # answer key.
            raise StorageError(f"{path}, line {number} is damaged") from None
    return result
