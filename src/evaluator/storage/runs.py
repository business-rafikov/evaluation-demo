"""Reads and writes the results of runs in the runs folder.

`RunReader` only reads and works without a lock. `RunWriter` holds an
exclusive lock, so only one process can write. The operating system
releases the lock when the process ends or crashes.
"""

import fcntl
import json
import os
import re
import secrets
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Any, Literal, Self

import yaml
from pydantic import BaseModel, ValidationError

from evaluator.records import CallRecord, CostRecord, RunManifest, ScoreRecord
from evaluator.storage.errors import LockedError, ResumeError, RunNotFoundError, StorageError

LOCK_FILE = ".lock"
CONFIG_FILE = "config.yaml"
CALLS_FILE = "calls.jsonl"
SCORES_FILE = "scores.jsonl"
COSTS_FILE = "costs.jsonl"
LABELS_FILE = "labels.csv"
LOCAL_KEY_FILE = ".local_key"
TEMPORARY_SUFFIX = ".tmp"
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")

type ReportFormat = Literal["json", "md"]


class RunReader:
    """Read-only access to the runs folder."""

    def __init__(self, root: Path) -> None:
        """Use this runs folder. It may not exist yet."""
        self._root = root

    def list_runs(self) -> list[str]:
        """Return the ids of all runs, sorted by name."""
        if not self._root.is_dir():
            return []
        return sorted(
            folder.name
            for folder in self._root.iterdir()
            if _RUN_ID.fullmatch(folder.name) and (folder / CONFIG_FILE).is_file()
        )

    def read_manifest(self, run_id: str) -> RunManifest:
        """Return the exact config and inputs of a run."""
        text = self._read_text(run_id, CONFIG_FILE)
        try:
            return RunManifest.model_validate(yaml.safe_load(text))
        except (yaml.YAMLError, ValidationError) as error:
            raise StorageError(f"Run {run_id}: {CONFIG_FILE} is damaged") from error

    def read_report(self, run_id: str, report_format: ReportFormat) -> str:
        """Return the finished report as text."""
        return self._read_text(run_id, f"report.{report_format}")

    def read_report_data(self, run_id: str) -> dict[str, Any] | None:
        """Return the JSON report, or None if there is no report yet."""
        try:
            data: dict[str, Any] = json.loads(self.read_report(run_id, "json"))
        except RunNotFoundError:
            # Raises again if the whole run is missing.
            self._run_dir(run_id)
            return None
        return data

    def read_calls(self, run_id: str) -> list[CallRecord]:
        """Return all finished calls of a run."""
        return list(_read_lines(self._run_dir(run_id) / CALLS_FILE, CallRecord))

    def read_scores(self, run_id: str) -> list[ScoreRecord]:
        """Return all scores of a run."""
        return list(_read_lines(self._run_dir(run_id) / SCORES_FILE, ScoreRecord))

    def read_costs(self) -> list[CostRecord]:
        """Return reserved and real costs of all runs."""
        return list(_read_lines(self._root / COSTS_FILE, CostRecord))

    def read_labels(self, run_id: str) -> str | None:
        """Return the file with human labels, if it exists."""
        path = self._run_dir(run_id) / LABELS_FILE
        return path.read_text(encoding="utf-8") if path.exists() else None

    def read_local_key(self) -> str | None:
        """Return the key for the command-line tool on this machine."""
        try:
            return (self._root / LOCAL_KEY_FILE).read_text(encoding="utf-8")
        except OSError:
            return None

    def _run_dir(self, run_id: str) -> Path:
        # The id can come from a user. The pattern keeps it inside the
        # runs folder.
        if not _RUN_ID.fullmatch(run_id):
            raise RunNotFoundError("Invalid run id")
        folder = self._root / run_id
        if not (folder / CONFIG_FILE).is_file():
            raise RunNotFoundError(f"Run {run_id} not found")
        return folder

    def _read_text(self, run_id: str, name: str) -> str:
        try:
            return (self._run_dir(run_id) / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise RunNotFoundError(f"Run {run_id} has no {name} yet") from None


class RunWriter(RunReader):
    """Read and write access.

    Holds the writer lock until it is closed.
    """

    def __init__(self, root: Path) -> None:
        """Take the lock and clean up after a crash."""
        super().__init__(root)
        root.mkdir(parents=True, exist_ok=True)
        self._append_lock = threading.Lock()
        self._lock_file: IO[bytes] = (root / LOCK_FILE).open("ab")
        try:
            fcntl.flock(self._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._lock_file.close()
            raise LockedError(
                f"Another process is already writing to {root}. "
                "Stop it first, or use a read-only command."
            ) from None
        try:
            self._clean_up_after_crash()
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> Self:
        """Return the open storage."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Release the lock."""
        self.close()

    def close(self) -> None:
        """Release the lock."""
        if not self._lock_file.closed:
            (self._root / LOCAL_KEY_FILE).unlink(missing_ok=True)
        self._lock_file.close()

    def create_run(self, run_id: str, manifest: RunManifest) -> None:
        """Create the run folder with its config."""
        if not _RUN_ID.fullmatch(run_id):
            raise StorageError("Invalid run id")
        folder = self._root / run_id
        if (folder / CONFIG_FILE).exists():
            raise StorageError(f"Run {run_id} already exists")
        # A folder without a config is left over from a crash and can be
        # reused.
        folder.mkdir(exist_ok=True)
        _sync_folder(self._root)
        text = yaml.safe_dump(
            manifest.model_dump(mode="json"), sort_keys=False, allow_unicode=True
        )
        self._write_atomically(folder / CONFIG_FILE, text)

    def resume_run(self, run_id: str, manifest: RunManifest) -> list[CallRecord]:
        """Return the finished calls.

        Raise ResumeError if the inputs of the run have changed.
        """
        saved = self.read_manifest(run_id)
        changed = [
            name
            for name in RunManifest.model_fields
            if name != "created_at" and getattr(saved, name) != getattr(manifest, name)
        ]
        if changed:
            raise ResumeError(f"Run {run_id} can't be resumed. Changed: {', '.join(changed)}")
        return self.read_calls(run_id)

    def append_call(self, run_id: str, record: CallRecord) -> None:
        """Save one finished call immediately."""
        self._append(self._run_dir(run_id) / CALLS_FILE, record)

    def append_scores(self, run_id: str, records: Sequence[ScoreRecord]) -> None:
        """Save scores."""
        self._append(self._run_dir(run_id) / SCORES_FILE, *records)

    def append_cost(self, record: CostRecord) -> None:
        """Save a reservation or a real cost.

        It is on disk when this returns.
        """
        self._append(self._root / COSTS_FILE, record)

    def write_report(self, run_id: str, data: dict[str, Any], markdown: str) -> None:
        """Save both report formats.

        Readers see the old or the new file, never a part of one.
        """
        folder = self._run_dir(run_id)
        text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        self._write_atomically(folder / "report.json", text)
        self._write_atomically(folder / "report.md", markdown)

    def write_labels(self, run_id: str, text: str) -> None:
        """Save the file with human labels."""
        self._write_atomically(self._run_dir(run_id) / LABELS_FILE, text)

    def create_local_key(self) -> str:
        """Create a new random key that only this user can read.

        It is valid until close().
        """
        key = secrets.token_urlsafe(32)
        path = self._root / LOCAL_KEY_FILE
        path.unlink(missing_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(key)
        return key

    def _check_open(self) -> None:
        if self._lock_file.closed:
            raise StorageError("The storage is closed")

    def _append(self, path: Path, *records: BaseModel) -> None:
        line = "".join(record.model_dump_json() + "\n" for record in records).encode()
        with self._append_lock:
            self._check_open()
            is_new = not path.exists()
            with path.open("ab", buffering=0) as file:
                start = file.seek(0, os.SEEK_END)
                try:
                    if file.write(line) != len(line):
                        raise StorageError(f"Could not write a full line to {path.name}")
                    os.fsync(file.fileno())
                except BaseException:
                    # A part of a line would damage the next one.
                    file.truncate(start)
                    raise
            if is_new:
                _sync_folder(path.parent)

    def _write_atomically(self, path: Path, text: str) -> None:
        self._check_open()
        temporary = path.with_name(path.name + TEMPORARY_SUFFIX)
        with temporary.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
        _sync_folder(path.parent)

    def _clean_up_after_crash(self) -> None:
        folders = [self._root, *(item for item in self._root.iterdir() if item.is_dir())]
        for folder in folders:
            for path in folder.glob(f"*{TEMPORARY_SUFFIX}"):
                path.unlink()
            for path in folder.glob("*.jsonl"):
                _remove_incomplete_line(path)


def _read_lines[T: BaseModel](path: Path, model: type[T]) -> Iterator[T]:
    if not path.exists():
        return
    with path.open("rb") as file:
        for number, line in enumerate(file, start=1):
            if not line.endswith(b"\n"):
                # The last line was not finished, because the process
                # crashed.
                return
            try:
                yield model.model_validate_json(line)
            except ValidationError as error:
                raise StorageError(f"{path.name}, line {number} is damaged") from error


def _remove_incomplete_line(path: Path) -> None:
    content = path.read_bytes()
    complete = content.rfind(b"\n") + 1
    if complete < len(content):
        with path.open("r+b") as file:
            file.truncate(complete)
            os.fsync(file.fileno())


def _sync_folder(folder: Path) -> None:
    # Without this, a new or renamed file can disappear after a power
    # failure.
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
