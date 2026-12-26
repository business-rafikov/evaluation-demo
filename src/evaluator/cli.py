"""Command-line tool."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from evaluator.api import create_app
from evaluator.config import Settings, SettingsError, load_settings
from evaluator.storage import RunReader, RunWriter, StorageError

logger = logging.getLogger("evaluator")


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return the exit code."""
    options = _parser().parse_args(arguments)
    try:
        settings = load_settings(os.environ)
        if options.command == "serve":
            _serve(settings, options.host, options.port)
            return 0
        reader = RunReader(Path(settings.runs_dir))
        if options.command == "runs":
            for run_id in reader.list_runs():
                print(run_id)
        else:
            print(reader.read_report(options.run_id, options.format))
    except (SettingsError, StorageError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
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
    return parser


def _serve(settings: Settings, host: str, port: int) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with RunWriter(Path(settings.runs_dir)) as storage:
        if not settings.api_keys:
            logger.warning("EVALUATOR_API_KEYS is not set: only the health check is available")
        if not settings.ai_enabled:
            logger.warning("AI calls are off: AI answers are fake")
        uvicorn.run(create_app(settings, storage), host=host, port=port, log_config=None)
