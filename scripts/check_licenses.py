"""Checks that all used packages have an allowed license.

It covers all locked packages, including indirect ones. It fails if a
package is missing in claude/legal/licenses.md, if the recorded version
or license differs from the installed package, or if the license is not
allowed or not known.
"""

import importlib.metadata
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
RECORD = ROOT / "claude" / "legal" / "licenses.md"
OWN_PACKAGE = "evaluator"

ALLOWED = {
    "0BSD",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
    "ISC",
    "LGPL-2.1-or-later",
    "LGPL-3.0-or-later",
    "MIT",
    "MPL-2.0",
    "PSF-2.0",
    "PostgreSQL",
    "Zlib",
}
# Only unambiguous names. "BSD License", for example, doesn't say which
# version it is.
CLASSIFIERS = {
    "Apache Software License": "Apache-2.0",
    "MIT License": "MIT",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
}
# The metadata of these packages is not clear. The license files of
# these versions were read.
READ_BY_HAND = {
    ("scipy", "1.18.1"): "BSD-3-Clause",
    ("patsy", "1.0.3"): "BSD-2-Clause AND PSF-2.0",
}


class LicenseError(ValueError):
    """The license expression can't be read."""


def is_allowed(expression: str) -> bool:
    """Evaluate an SPDX expression.

    Every part of AND must be allowed, and at least one part of OR.
    """
    tokens = re.findall(r"[()]|[^\s()]+", expression)

    def term() -> bool:
        if not tokens:
            raise LicenseError(expression)
        token = tokens.pop(0)
        if token == "(":  # noqa: S105 - not a password
            value = either()
            if not tokens or tokens.pop(0) != ")":
                raise LicenseError(expression)
            return value
        if token in {")", "AND", "OR", "WITH"}:
            raise LicenseError(expression)
        if tokens and tokens[0] == "WITH":
            # An exception only adds rights, but it is not evaluated
            # here: ask the owner.
            del tokens[:2]
            return False
        return token in ALLOWED

    def both() -> bool:
        value = term()
        while tokens and tokens[0] == "AND":
            tokens.pop(0)
            value = term() and value
        return value

    def either() -> bool:
        value = both()
        while tokens and tokens[0] == "OR":
            tokens.pop(0)
            value = both() or value
        return value

    result = either()
    if tokens:
        raise LicenseError(expression)
    return result


def normalize(name: str) -> str:
    """Return the package name in its standard form."""
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_license(name: str) -> str | None:
    """Return the declared license, or None if it is not clear."""
    metadata = importlib.metadata.metadata(name)
    expression = metadata.get("License-Expression")
    if expression:
        return str(expression)
    if (name, metadata["Version"]) in READ_BY_HAND:
        return READ_BY_HAND[name, metadata["Version"]]
    text = str(metadata.get("License") or "")
    if re.fullmatch(r"[\w.-]+( (OR|AND) [\w.-]+)*", text) and is_allowed(text):
        return text
    names = {
        value.rsplit("::", 1)[-1].strip()
        for value in metadata.get_all("Classifier") or []
        if value.startswith("License ::")
    }
    if len(names) == 1:
        return CLASSIFIERS.get(names.pop())
    return None


def read_record(text: str) -> dict[str, tuple[str, str]]:
    """Read the package table: name -> version and license."""
    section = text.split("## Python packages", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| ([^|]+?) \| ([^|]+?) \| ([^|]+?) \| [^|]+ \|$", section, re.MULTILINE)
    return {normalize(name): (version, license_) for name, version, license_ in rows[2:]}


def find_problems(locked: dict[str, str], record: dict[str, tuple[str, str]]) -> list[str]:
    """Compare the lock file, the record and the installed packages."""
    problems = [f"{name}: recorded, but not in uv.lock" for name in record if name not in locked]
    for name, version in locked.items():
        if name not in record:
            problems.append(f"{name} {version}: not recorded in {RECORD.name}")
            continue
        recorded_version, recorded_license = record[name]
        if recorded_version != version:
            problems.append(f"{name}: recorded {recorded_version}, locked {version}")
        try:
            if not is_allowed(recorded_license):
                problems.append(f"{name}: license {recorded_license} is not allowed")
        except LicenseError:
            problems.append(f"{name}: license {recorded_license!r} can't be read")
        try:
            actual = installed_license(name)
        except importlib.metadata.PackageNotFoundError:
            # Needed only on another operating system. The recorded
            # license was checked.
            continue
        if actual != recorded_license:
            problems.append(f"{name}: recorded {recorded_license}, package declares {actual}")
    return problems


def main() -> int:
    """Run the check."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = {
        normalize(package["name"]): package["version"]
        for package in lock["package"]
        if package["name"] != OWN_PACKAGE
    }
    problems = find_problems(locked, read_record(RECORD.read_text(encoding="utf-8")))
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"Licenses: {len(locked)} packages checked, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
