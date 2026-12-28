"""Tests that no results are lost or damaged.

They include a crash during writing, resuming a run, a second writing
process and parallel writes.
"""

import json
import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

from evaluator.records import CallRecord, CostRecord, RunManifest, ScoreRecord
from evaluator.storage import (
    LockedError,
    ResumeError,
    RunNotFoundError,
    RunReader,
    RunWriter,
    StorageError,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def manifest(**changes: object) -> RunManifest:
    values = {
        "created_at": NOW,
        "seed": 1,
        "case_set_hash": "abc",
        "prompt_versions": {"judge": "1"},
        "models": {"judge": "fake"},
        "config": {"repeats": 3, "mid": 0.1},
    }
    return RunManifest.model_validate(values | changes)


def call(case_id: str = "c1", repeat: int = 0) -> CallRecord:
    return CallRecord(
        kind="system",
        system="A",
        case_id=case_id,
        repeat=repeat,
        status="ok",
        attempts=1,
        started_at=NOW,
        duration_ms=5,
        response={"answer": {"text": "line\nbreak \u2028 žluť"}},
    )


def cost(number: int) -> CostRecord:
    return CostRecord(
        type="reserved", reservation_id=str(number), run_id="r1", at=NOW, amount_microusd=number
    )


@pytest.fixture
def writer(tmp_path: Path) -> Iterator[RunWriter]:
    with RunWriter(tmp_path) as storage:
        storage.create_run("r1", manifest())
        yield storage


def hold_lock(root: Path) -> subprocess.Popen[str]:
    code = (
        "import sys, time; from pathlib import Path; from evaluator.storage import RunWriter;"
        "w = RunWriter(Path(sys.argv[1])); print('locked', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(root)], stdout=subprocess.PIPE, text=True
    )
    assert process.stdout is not None
    assert process.stdout.readline() == "locked\n"
    return process


def test_records_are_read_back_unchanged(writer: RunWriter, tmp_path: Path) -> None:
    score = ScoreRecord(
        source="automatic",
        criterion="sum",
        system="A",
        case_id="c1",
        repeat=0,
        metrics={"f1": 1.0},
    )
    writer.append_call("r1", call())
    writer.append_scores("r1", [score])
    writer.append_cost(cost(1))
    reader = RunReader(tmp_path)
    assert reader.read_calls("r1") == [call()]
    assert reader.read_scores("r1") == [score]
    assert reader.read_costs() == [cost(1)]
    assert reader.read_manifest("r1") == manifest()
    assert reader.list_runs() == ["r1"]


def test_second_writing_process_is_refused_but_reading_works(tmp_path: Path) -> None:
    with RunWriter(tmp_path) as storage:
        storage.create_run("r1", manifest())
    process = hold_lock(tmp_path)
    try:
        with pytest.raises(LockedError, match="already writing"):
            RunWriter(tmp_path)
        assert RunReader(tmp_path).list_runs() == ["r1"]
    finally:
        process.kill()
        process.communicate()


def test_lock_is_released_when_the_process_is_killed(tmp_path: Path) -> None:
    process = hold_lock(tmp_path)
    process.send_signal(signal.SIGKILL)
    process.communicate()
    RunWriter(tmp_path).close()


def test_incomplete_last_line_is_ignored_and_removed(writer: RunWriter, tmp_path: Path) -> None:
    writer.append_call("r1", call("c1"))
    writer.close()
    path = tmp_path / "r1" / "calls.jsonl"
    with path.open("ab") as file:
        file.write(b'{"kind": "system", "sys')
    assert [item.case_id for item in RunReader(tmp_path).read_calls("r1")] == ["c1"]
    with RunWriter(tmp_path) as again:
        again.append_call("r1", call("c2"))
        assert [item.case_id for item in again.read_calls("r1")] == ["c1", "c2"]


def test_damaged_line_in_the_middle_is_an_error(writer: RunWriter, tmp_path: Path) -> None:
    (tmp_path / "costs.jsonl").write_bytes(b"broken\n")
    writer.append_cost(cost(1))
    with pytest.raises(StorageError, match="line 1 is damaged"):
        writer.read_costs()


def test_failed_append_leaves_no_part_of_a_line(
    writer: RunWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer.append_cost(cost(1))
    real_fsync = os.fsync

    def disk_full(descriptor: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", disk_full)
    with pytest.raises(OSError, match="disk full"):
        writer.append_cost(cost(2))
    monkeypatch.setattr(os, "fsync", real_fsync)
    writer.append_cost(cost(3))
    assert writer.read_costs() == [cost(1), cost(3)]


def test_parallel_writes_are_all_saved(writer: RunWriter) -> None:
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda number: writer.append_cost(cost(number)), range(400)))
    assert sorted(item.amount_microusd for item in writer.read_costs()) == list(range(400))


def test_crash_while_writing_a_report_keeps_the_old_one(
    writer: RunWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer.write_report("r1", {"version": 1}, "old")

    def crash(self: Path, target: Path) -> Path:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", crash)
        with pytest.raises(KeyboardInterrupt):
            writer.write_report("r1", {"version": 2}, "new")
    writer.close()
    assert (tmp_path / "r1" / "report.json.tmp").exists()
    with RunWriter(tmp_path) as again:
        assert json.loads(again.read_report("r1", "json")) == {"version": 1}
        assert not (tmp_path / "r1" / "report.json.tmp").exists()


def test_resume_returns_finished_calls(writer: RunWriter) -> None:
    writer.append_call("r1", call("c1"))
    later = manifest(created_at=datetime(2026, 1, 2, tzinfo=UTC))
    assert writer.resume_run("r1", later) == [call("c1")]


@pytest.mark.parametrize(
    "changes",
    [{"config": {"repeats": 5, "mid": 0.1}}, {"case_set_hash": "other"}, {"models": {}}],
)
def test_resume_is_refused_if_inputs_changed(
    writer: RunWriter, changes: dict[str, object]
) -> None:
    with pytest.raises(ResumeError, match=next(iter(changes))):
        writer.resume_run("r1", manifest(**changes))


@pytest.mark.parametrize("run_id", ["../r1", "", ".", "a/b", "/etc", "r1\n", "x" * 65])
def test_run_id_cannot_leave_the_runs_folder(writer: RunWriter, run_id: str) -> None:
    with pytest.raises(RunNotFoundError):
        writer.read_manifest(run_id)
    with pytest.raises(StorageError):
        writer.create_run(run_id, manifest())


def test_existing_run_is_not_overwritten(writer: RunWriter) -> None:
    with pytest.raises(StorageError, match="already exists"):
        writer.create_run("r1", manifest(seed=2))


def test_closed_storage_refuses_to_write(writer: RunWriter) -> None:
    writer.close()
    with pytest.raises(StorageError, match="closed"):
        writer.append_cost(cost(1))
    with pytest.raises(StorageError, match="closed"):
        writer.write_report("r1", {}, "")


def test_reading_an_empty_folder_creates_nothing(tmp_path: Path) -> None:
    reader = RunReader(tmp_path / "runs")
    assert reader.list_runs() == []
    assert reader.read_costs() == []
    assert not (tmp_path / "runs").exists()
