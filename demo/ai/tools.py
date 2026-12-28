"""Calculations that the AI model can ask for.

Code calculates exactly, while a model can make mistakes. The tools use
only the data of the current case.
"""

from collections.abc import Callable
from typing import Any


class UnknownToolError(Exception):
    """There is no calculation with this name."""


def run_tool(name: str, argument: str, data: dict[str, Any]) -> str:
    """Return the result as text.

    A wrong argument gives a hint instead of an error.
    """
    tool = _TOOLS.get(name)
    if tool is None:
        raise UnknownToolError(name)
    return tool(argument.strip(), data)


def _check_balances(argument: str, data: dict[str, Any]) -> str:
    lines = ["period,calculated closing,given closing,difference"]
    for row in data["balances"]:
        calculated = row["opening"] + row["incoming"] - row["outgoing"]
        difference = row["closing"] - calculated
        lines.append(f"{row['period']},{calculated:.2f},{row['closing']:.2f},{difference:.2f}")
    return "\n".join(lines)


def _list_payments(argument: str, data: dict[str, Any]) -> str:
    rows = [row for row in data["transactions"] if row["counterparty"] == argument]
    if not rows:
        return "No payments. Use the exact name of a counterparty from the data."
    return "\n".join(
        f"{row['id']},{row['date']},{row['direction']},{row['account']},{row['amount']},"
        f"{row['reference']}"
        for row in sorted(rows, key=lambda row: row["date"])
    )


def _yearly_change(argument: str, data: dict[str, Any]) -> str:
    if argument not in ("incoming", "outgoing"):
        return "The argument must be incoming or outgoing."
    history = data["history"]
    return "\n".join(
        f"{now['period']},{(now[argument] / before[argument] - 1) * 100:+.1f}%"
        for before, now in zip(history, history[12:], strict=False)
        if before[argument]
    )


def _season(argument: str, data: dict[str, Any]) -> str:
    if argument not in ("incoming", "outgoing"):
        return "The argument must be incoming or outgoing."
    history = data["history"]
    average = sum(row[argument] for row in history) / len(history)
    lines = []
    for month in range(1, 13):
        values = [row[argument] for row in history if row["period"].endswith(f"-{month:02d}")]
        if values and average:
            lines.append(f"month {month:02d}: {sum(values) / len(values) / average:.3f}")
    return "\n".join(lines)


_TOOLS: dict[str, Callable[[str, dict[str, Any]], str]] = {
    "check_balances": _check_balances,
    "list_payments": _list_payments,
    "yearly_change": _yearly_change,
    "season": _season,
}
