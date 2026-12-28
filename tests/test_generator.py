"""Tests that the generated cases follow their own rules.

For example, balances must add up. The checks don't use the code of the
generator that they test.
"""

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pytest

from evaluator.storage import Case, CaseStore
from generator.__main__ import write_all

STORE = CaseStore(Path("dataset"), Path("evaluation"))
SETS = ["anomalies/development", "anomalies/final", "forecasts/development", "forecasts/final"]


def cases(name: str) -> tuple[Case, ...]:
    return STORE.read(name).cases


def reported(case: Case, kind: str) -> set[str]:
    return {item["id"] for item in case.key.answer["anomalies"] if item["type"] == kind}


def by_party(case: Case) -> dict[str, list[dict[str, Any]]]:
    result = defaultdict(list)
    for payment in case.input.data["transactions"]:
        if payment["direction"] == "out":
            result[payment["counterparty"]].append(payment)
    return result


def test_saved_files_match_the_generator(tmp_path: Path) -> None:
    write_all(CaseStore(tmp_path / "dataset", tmp_path / "evaluation"))
    for name in [*SETS, "sums/demo"]:
        for folder in ("dataset", "evaluation"):
            saved = Path(folder) / f"{name}.jsonl"
            assert saved.read_bytes() == (tmp_path / folder / f"{name}.jsonl").read_bytes()


def test_sizes_and_separate_companies() -> None:
    companies = {name: {case.key.company for case in cases(name)} for name in SETS}
    assert [len(companies[name]) for name in SETS] == [200, 450, 200, 450]
    assert len(set().union(*companies.values())) == 1300
    for path in [*Path("dataset").rglob("*"), *Path("evaluation").rglob("*")]:
        assert path.stat().st_size < 50_000_000


@pytest.mark.parametrize("name", SETS)
def test_inputs_do_not_show_the_answer(name: str) -> None:
    words = ("anomal", "duplicate", '"clean"', "answer", "planted", "shift", "missing", "unusual")
    for case in cases(name):
        text = json.dumps(case.input.model_dump()).lower()
        assert not [word for word in words if word in text]


@pytest.mark.parametrize("name", SETS[:2])
def test_balances_add_up_except_for_planted_errors(name: str) -> None:
    for case in cases(name):
        totals: Counter[tuple[str, str]] = Counter()
        for payment in case.input.data["transactions"]:
            totals[payment["date"][:7], payment["direction"]] += round(payment["amount"] * 100)
        previous, wrong = None, set()
        for row in case.input.data["balances"]:
            cents = {
                key: round(row[key] * 100)
                for key in ("opening", "incoming", "outgoing", "closing")
            }
            assert cents["incoming"] == totals[row["period"], "in"]
            assert cents["outgoing"] == totals[row["period"], "out"]
            assert previous in (None, cents["opening"])
            previous = cents["closing"]
            if cents["opening"] + cents["incoming"] - cents["outgoing"] != cents["closing"]:
                wrong.add(row["period"])
        assert wrong == reported(case, "balance_mismatch")


@pytest.mark.parametrize("name", SETS[:2])
def test_answer_keys_match_the_rules_in_the_question(name: str) -> None:
    for case in cases(name):
        notes = " ".join(note["text"] for note in case.input.data["notes"])
        periods = [row["period"] for row in case.input.data["balances"]]
        weekend, duplicates, accounts, missing = set(), set(), set(), set()
        for party, payments in by_party(case).items():
            seen = set()
            for payment in payments:
                if dt.date.fromisoformat(payment["date"]).weekday() >= 5:
                    weekend.add(payment["id"])
                if payment["reference"] in seen:
                    duplicates.add(payment["id"])
                seen.add(payment["reference"])
            usual = payments[0]["account"]
            changed = [item for item in payments if item["account"] != usual]
            if changed and f"{party} confirmed" not in notes:
                accounts.add(changed[0]["id"])
            months = {payment["date"][:7] for payment in payments}
            regular = payments[0]["reference"].startswith(party)
            if regular and f"contract with {party} ended" not in notes:
                missing |= set(periods) - months
        explained = "at the weekend" in notes
        assert len(weekend - reported(case, "unusual_timing")) == int(explained)
        assert reported(case, "unusual_timing") <= weekend
        assert duplicates == reported(case, "duplicate_payment")
        assert accounts == reported(case, "changed_account")
        assert missing == reported(case, "missing_payment")


@pytest.mark.parametrize("name", SETS[:2])
def test_unusual_amounts_are_clearly_the_highest(name: str) -> None:
    for case in cases(name):
        for payments in by_party(case).values():
            for payment in payments:
                if payment["id"] in reported(case, "unusual_amount"):
                    others = [item["amount"] for item in payments if item is not payment]
                    assert payment["amount"] > 2.4 * max(others)


@pytest.mark.parametrize("name", SETS[:2])
def test_there_are_clean_cases_and_legitimate_exceptions(name: str) -> None:
    items = cases(name)
    clean = [case for case in items if not case.key.answer["anomalies"]]
    assert 0.25 < len(clean) / len(items) < 0.45
    assert all(("clean" in case.key.tags) == (case in clean) for case in items)
    assert sum(len(case.key.tags) > 1 for case in clean) > 20


@pytest.mark.parametrize("name", SETS[2:])
def test_forecast_input_ends_before_the_forecast_period(name: str) -> None:
    for case in cases(name):
        history, answer = case.input.data["history"], case.key.answer
        assert len(history) == 36
        first = case.key.question.split("history: ")[1][:7]
        assert history[-1]["period"] < first
        assert all(note["period"] <= history[-1]["period"] for note in case.input.data["notes"])
        previous = None
        for row in history:
            assert previous in (None, row["opening"])
            assert row["opening"] + row["incoming"] - row["outgoing"] == pytest.approx(
                row["closing"], abs=0.006
            )
            previous = row["closing"]
        for received, paid, balance in zip(
            answer["incoming"], answer["outgoing"], answer["balance"], strict=True
        ):
            assert previous is not None
            assert previous + received - paid == pytest.approx(balance, abs=0.006)
            previous = balance
        # No real value of the forecast period may appear in the input.
        known = {row[key] for row in history for key in ("incoming", "outgoing", "closing")}
        assert not known & {*answer["incoming"], *answer["outgoing"], *answer["balance"]}
