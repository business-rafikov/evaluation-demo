"""Writes JSON in the same way everywhere in the service.

NaN and infinity are refused, because they are not valid JSON.
"""

import json
from typing import Any


def to_json(value: Any, indent: int | None = None) -> str:
    """Write JSON. Letters outside ASCII stay readable."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indent)
