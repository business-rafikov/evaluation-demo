"""Writes all test cases to files with `python -m generator`.

Input data goes to dataset/, questions and answer keys to evaluation/.
"""

from pathlib import Path

from evaluator.storage import CaseStore
from generator import anomalies, forecasts, sums
from generator.common import SPLITS


def write_all(store: CaseStore) -> None:
    """Create and save every case set."""
    for split in SPLITS:
        store.write(f"anomalies/{split.name}", anomalies.generate(split))
        store.write(f"forecasts/{split.name}", forecasts.generate(split))
    store.write("sums/demo", sums.generate())


if __name__ == "__main__":
    write_all(CaseStore(Path("dataset"), Path("evaluation")))
