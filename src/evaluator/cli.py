"""Command-line tool for people: `python -m evaluator`.

Commands that change something, such as starting a run, are sent to the
running service. Commands that only read, such as showing a report, read
the files directly.
"""

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx2
import uvicorn

from evaluator.api import KEY_HEADER, create_app
from evaluator.config import Settings, SettingsError, load_settings
from evaluator.storage import RunReader, RunWriter, StorageError, read_text, read_yaml, write_text

DEFAULT_URL = "http://127.0.0.1:8000"
POLL_SECONDS = 3.0
logger = logging.getLogger("evaluator")


class ServiceError(Exception):
    """The service refused a command or is not running."""


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return the exit code."""
    options = _parser().parse_args(arguments)
    try:
        settings = load_settings(os.environ)
        if options.command == "serve":
            _serve(settings, options.host, options.port)
        elif options.command in ("runs", "report", "logs"):
            _read(RunReader(Path(settings.runs_dir)), options)
        else:
            with _connect(settings, options.url) as http:
                _write(http, options)
    except (SettingsError, StorageError, ServiceError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped watching. The run continues in the service.", file=sys.stderr)
        return 130
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evaluator", description="Compare two AI-based systems.")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the service, the only process that writes")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    commands.add_parser("runs", help="list all runs")
    report = commands.add_parser("report", help="show the report of a run")
    report.add_argument("run_id")
    report.add_argument("--format", choices=["md", "json"], default="md")
    logs = commands.add_parser("logs", help="show all finished calls of a run")
    logs.add_argument("run_id")

    service = argparse.ArgumentParser(add_help=False)
    service.add_argument("--url", default=DEFAULT_URL, help="address of the running service")
    watch = argparse.ArgumentParser(add_help=False)
    watch.add_argument("--no-wait", action="store_true", help="don't wait for the end of the run")

    run = commands.add_parser("run", parents=[service, watch], help="start a run")
    run.add_argument("config", type=Path, help="YAML or JSON file")
    run.add_argument("--dry-run", action="store_true", help="only show the calls and the cost")
    resume = commands.add_parser("resume", parents=[service, watch], help="continue a stopped run")
    resume.add_argument("run_id")
    for name, text in (("pause", "stop a run after the open calls"), ("status", "show the state")):
        commands.add_parser(name, parents=[service], help=text).add_argument("run_id")
    create = commands.add_parser(
        "labels-create", parents=[service], help="write a file for human scores"
    )
    create.add_argument("run_id")
    create.add_argument("file", help="new CSV file, or - for the screen")
    create.add_argument("--answers", type=int, default=60)
    load = commands.add_parser("labels-import", parents=[service], help="read the filled file")
    load.add_argument("run_id")
    load.add_argument("file", help="filled CSV file, or - for standard input")
    return parser


def _serve(settings: Settings, host: str, port: int) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # This library logs full addresses at INFO level.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    with RunWriter(Path(settings.runs_dir)) as storage:
        if not settings.api_keys:
            logger.warning(
                "EVALUATOR_API_KEYS is not set: only the command-line tool on this machine can "
                "use the service"
            )
        if not settings.ai_enabled:
            logger.warning("FAKE AI: AI calls are off, all AI answers are fake")
        uvicorn.run(
            create_app(settings, storage), host=host, port=port, log_config=None, access_log=False
        )


def _read(reader: RunReader, options: argparse.Namespace) -> None:
    if options.command == "runs":
        for run_id in reader.list_runs():
            print(run_id)
    elif options.command == "report":
        print(reader.read_report(options.run_id, options.format))
    else:
        for call in reader.read_calls(options.run_id):
            print(call.model_dump_json())


def _connect(settings: Settings, url: str) -> httpx2.Client:
    key = RunReader(Path(settings.runs_dir)).read_local_key()
    if key is None and settings.api_keys:
        key = settings.api_keys[0].get_secret_value()
    if key is None:
        raise ServiceError(
            "The service is not running on this machine, and EVALUATOR_API_KEYS is not set"
        )
    return httpx2.Client(base_url=url, headers={KEY_HEADER: key}, trust_env=False, timeout=120)


def _write(http: httpx2.Client, options: argparse.Namespace) -> None:
    match options.command:
        case "run":
            config = read_yaml(options.config)
            if options.dry_run:
                _show(_send(http, "POST", "/v1/runs/plan", config))
                return
            run_id = str(_send(http, "POST", "/v1/runs", config)["run_id"])
            print(f"Run {run_id} started")
            _watch(http, run_id, options.no_wait)
        case "resume":
            _send(http, "POST", f"/v1/runs/{options.run_id}/resume")
            _watch(http, options.run_id, options.no_wait)
        case "pause":
            _send(http, "POST", f"/v1/runs/{options.run_id}/pause")
            print("The run stops after the open calls")
        case "status":
            state = _send(http, "GET", f"/v1/runs/{options.run_id}")
            _show({name: state[name] for name in STATUS_FIELDS})
        case "labels-create":
            path = f"/v1/runs/{options.run_id}/labels?answers={options.answers}"
            text = _request(http, "POST", path).text
            if options.file == "-":
                print(text, end="")
                return
            write_text(Path(options.file), text)
            print(f"Fill in the column 'score' in {options.file}")
        case "labels-import":
            text = sys.stdin.read() if options.file == "-" else read_text(Path(options.file))
            body = {"csv": text}
            count = _send(http, "PUT", f"/v1/runs/{options.run_id}/labels", body)["labels"]
            print(f"{count} labels saved. The report is updated")


STATUS_FIELDS = ("run_id", "status", "finished_calls", "total_calls", "cost_usd", "reason")


def _watch(http: httpx2.Client, run_id: str, no_wait: bool) -> None:
    if no_wait:
        return
    while True:
        state = _send(http, "GET", f"/v1/runs/{run_id}")
        print(
            f"{state['status']}: {state['finished_calls']} of {state['total_calls']} calls, "
            f"${state['cost_usd']:.4f}",
            file=sys.stderr,
        )
        if state["status"] != "running":
            break
        time.sleep(POLL_SECONDS)
    print(_request(http, "GET", f"/v1/runs/{run_id}/report?format=md").text)


def _send(http: httpx2.Client, method: str, path: str, body: Any = None) -> dict[str, Any]:
    data: dict[str, Any] = _request(http, method, path, body).json()
    return data


def _request(http: httpx2.Client, method: str, path: str, body: Any = None) -> httpx2.Response:
    try:
        response = http.request(method, path, json=body)
    except httpx2.HTTPError as error:
        raise ServiceError(f"No answer from the service: {type(error).__name__}") from None
    except TypeError:
        raise ServiceError("The config has a value that is not text or a number") from None
    if response.is_success:
        return response
    try:
        message = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        message = f"status {response.status_code}"
    raise ServiceError(message)


def _show(data: dict[str, Any]) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))
