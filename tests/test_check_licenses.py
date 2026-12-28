"""Tests that the license check finds forbidden licenses."""

import pytest

from scripts.check_licenses import LicenseError, find_problems, is_allowed, read_record


@pytest.mark.parametrize(
    ("expression", "allowed"),
    [
        ("MIT", True),
        ("GPL-3.0-only", False),
        ("Apache-2.0 OR GPL-3.0-only", True),
        ("MIT AND GPL-3.0-only", False),
        ("GPL-3.0-only AND MIT", False),
        ("MIT AND (GPL-2.0-only OR BSD-3-Clause)", True),
        ("GPL-3.0-only WITH GCC-exception-3.1", False),
        ("UNKNOWN", False),
    ],
)
def test_license_expressions(expression: str, allowed: bool) -> None:
    assert is_allowed(expression) is allowed


@pytest.mark.parametrize("expression", ["", "MIT AND", "(MIT", "MIT BSD-3-Clause"])
def test_unreadable_expressions(expression: str) -> None:
    with pytest.raises(LicenseError):
        is_allowed(expression)


def test_problems_are_found() -> None:
    record = {
        "old": ("1", "MIT"),
        "pytest": ("1", "GPL-3.0-only"),
        "windows-only": ("1", "SSPL-1.0"),
    }
    text = "\n".join(find_problems({"pytest": "2", "windows-only": "1", "new": "1"}, record))
    assert "old: recorded, but not in uv.lock" in text
    assert "new 1: not recorded" in text
    assert "pytest: recorded 1, locked 2" in text
    assert "pytest: license GPL-3.0-only is not allowed" in text
    assert "package declares MIT" in text
    assert "windows-only: license SSPL-1.0 is not allowed" in text


def test_record_table_is_read() -> None:
    header = "## Python packages\n\n| N | V | L | P |\n| --- | --- | --- | --- |\n"
    text = header + "| A_b | 1 | MIT | x |\n\n## Other\n\n| c | 1 | MIT | x |\n"
    assert read_record(text) == {"a-b": ("1", "MIT")}
