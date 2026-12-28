"""Reads and writes single files that are not a part of a run.

Examples are the models file, run configs and files that the user names
on the command line.
"""

from pathlib import Path
from typing import Any

import yaml

from evaluator.storage.errors import StorageError


def read_yaml(path: Path) -> Any:
    """Read a YAML or JSON file. JSON is a part of YAML."""
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StorageError(f"File {path} not found") from None
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise StorageError(f"File {path} is not valid YAML or JSON") from error


def read_text(path: Path) -> str:
    """Read a text file that the user has chosen."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise StorageError(f"Can't read {path}: {type(error).__name__}") from None


def write_text(path: Path, text: str) -> None:
    """Create a new text file. An existing file is never replaced."""
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except OSError as error:
        raise StorageError(f"Can't write {path}: {type(error).__name__}") from None
