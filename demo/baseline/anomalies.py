"""Finds anomalies in payments with fixed rules, without AI.

It can't read notes, which is its known weakness.
"""

import datetime as dt
from collections import Counter, defaultdict
from statistics import median
from typing import Any

# Chosen on development cases, see claude/main/demo.md.
AMOUNT_FACTOR = 2.2
SATURDAY = 5


def find_anomalies(data: dict[str, Any]) -> list[dict[str, str]]:
    """Return anomalies in the answer format of the question."""
    outgoing = defaultdict(list)
    for payment in data["transactions"]:
        if payment["direction"] == "out":
            outgoing[payment["counterparty"]].append(payment)
    periods = [row["period"] for row in data["balances"]]

    found: set[tuple[str, str]] = set()
    for payments in outgoing.values():
        found |= _payment_problems(payments)
        found |= {(period, "missing_payment") for period in _missing(payments, periods)}
    for row in data["balances"]:
        if abs(row["opening"] + row["incoming"] - row["outgoing"] - row["closing"]) > 0.005:
            found.add((row["period"], "balance_mismatch"))
    return [{"id": item, "type": kind} for item, kind in sorted(found)]


def _payment_problems(payments: list[dict[str, Any]]) -> set[tuple[str, str]]:
    found = set()
    references: set[str] = set()
    typical = median(payment["amount"] for payment in payments)
    usual = Counter(payment["account"] for payment in payments).most_common(1)[0][0]
    changed = [payment for payment in payments if payment["account"] != usual]
    if changed:
        found.add((changed[0]["id"], "changed_account"))
    for payment in payments:
        if payment["reference"] in references:
            found.add((payment["id"], "duplicate_payment"))
        references.add(payment["reference"])
        if payment["amount"] > AMOUNT_FACTOR * typical:
            found.add((payment["id"], "unusual_amount"))
        if dt.date.fromisoformat(payment["date"]).weekday() >= SATURDAY:
            found.add((payment["id"], "unusual_timing"))
    return found


def _missing(payments: list[dict[str, Any]], periods: list[str]) -> set[str]:
    """Return the missing month of a regular payment.

    Regular means exactly once in every other month.
    """
    months = Counter(payment["date"][:7] for payment in payments)
    if len(months) != len(periods) - 1 or max(months.values()) > 1:
        return set()
    return set(periods) - set(months)
