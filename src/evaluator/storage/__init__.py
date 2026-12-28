"""Reads and writes all files of the service.

No other package opens files, so that a database could replace them
later without changes elsewhere.
"""

from evaluator.storage.cases import Case, CaseInput, CaseKey, CaseSet, CaseStore
from evaluator.storage.errors import (
    LockedError,
    ResumeError,
    RunNotFoundError,
    StorageError,
)
from evaluator.storage.files import read_text, read_yaml, write_text
from evaluator.storage.runs import ReportFormat, RunReader, RunWriter

__all__ = [
    "Case",
    "CaseInput",
    "CaseKey",
    "CaseSet",
    "CaseStore",
    "LockedError",
    "ReportFormat",
    "ResumeError",
    "RunNotFoundError",
    "RunReader",
    "RunWriter",
    "StorageError",
    "read_text",
    "read_yaml",
    "write_text",
]
