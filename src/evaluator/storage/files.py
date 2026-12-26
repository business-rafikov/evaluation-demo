"""Small config files."""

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
