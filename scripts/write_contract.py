"""Writes contract/openapi.yaml, the contract for tested systems.

It is generated from src/evaluator/contract.py. Run it after a change
there.
"""

from pathlib import Path

import yaml

from evaluator.contract import openapi_document

CONTRACT = Path(__file__).parent.parent / "contract" / "openapi.yaml"


def render() -> str:
    """Return the file content."""
    return yaml.safe_dump(openapi_document(), sort_keys=False)


if __name__ == "__main__":
    CONTRACT.write_text(render(), encoding="utf-8")
