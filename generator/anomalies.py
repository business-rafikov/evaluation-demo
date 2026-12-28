"""Creates the cases of scenario 1: find anomalies in payments.

Each case has six months of payments of one company, with planted
anomalies. The type definitions in QUESTION are the rules that these
anomalies follow. Unusual but legitimate payments are explained by a
note or by a different invoice number.
"""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from evaluator.storage import Case, CaseInput, CaseKey
from generator.common import (
    Split,
    add_months,
    company_name,
    days_in_month,
    money,
    month_name,
    rng_for,
)

SCENARIO = 1
MONTHS = 6
CLEAN_SHARE = 0.35
LEGITIMATE_SHARE = 0.5

QUESTION = """\
Find the anomalies in the payments of this company. All amounts are in EUR.
Report only these types:
- duplicate_payment: the same invoice was paid twice. Report the ID of the later payment.
- unusual_amount: an outgoing payment is far above the usual amounts for this counterparty. \
Report the transaction ID.
- unusual_timing: an outgoing payment was made on a Saturday or Sunday. Report the transaction ID.
- changed_account: an outgoing payment went to a different account than the counterparty's \
usual one. Report the ID of the first payment to the different account.
- missing_payment: a payment that is made every month is missing in one month. Report the period, \
for example 2025-03.
- balance_mismatch: opening balance + incoming - outgoing is not equal to the closing balance. \
Report the period.
A payment or change that is explained in the notes is not an anomaly.
Some companies have no anomalies. Then return an empty list.
Answer format: {"anomalies": [{"id": "...", "type": "..."}]}"""

TYPES = (
    "duplicate_payment",
    "unusual_amount",
    "unusual_timing",
    "changed_account",
    "missing_payment",
    "balance_mismatch",
)
LEGITIMATE = (
    "explained_amount",
    "explained_timing",
    "explained_account",
    "ended_contract",
    "second_invoice",
)


@dataclass
class _Payment:
    date: dt.date
    direction: str
    party: str
    account: str
    cents: int
    reference: str
    anomaly: str | None = None


@dataclass
class _Company:
    """Everything that is built up for one case."""

    rng: np.random.Generator
    months: list[tuple[int, int]]
    payments: list[_Payment] = field(default_factory=list)
    notes: list[tuple[dt.date, str]] = field(default_factory=list)
    # (period, anomaly type)
    periods: list[tuple[str, str]] = field(default_factory=list)
    monthly: list[str] = field(default_factory=list)
    suppliers: list[str] = field(default_factory=list)

    def account(self) -> str:
        return f"ACC-{self.rng.integers(100_000, 1_000_000)}"

    def working_day(self, month: tuple[int, int], day: int) -> dt.date:
        date = dt.date(*month, min(day, days_in_month(*month)))
        step = dt.timedelta(days=-1 if date.day > 15 else 1)
        while date.weekday() >= 5:
            date += step
        return date

    def of(self, party: str) -> list[_Payment]:
        return sorted((p for p in self.payments if p.party == party), key=lambda p: p.date)

    def invoice(self) -> str:
        return f"INV-{self.rng.integers(10_000, 100_000)}"


def generate(split: Split) -> list[Case]:
    """Create all cases of one split."""
    return [_case(split, number) for number in range(split.cases)]


def _case(split: Split, number: int) -> Case:
    rng = rng_for(SCENARIO, split, number)
    start = add_months(2023, 1, int(rng.integers(0, 30)))
    company = _Company(rng, [add_months(*start, offset) for offset in range(MONTHS)])
    _add_normal_payments(company)

    clean = rng.random() < CLEAN_SHARE
    count = 0 if clean else int(rng.integers(1, 4))
    planted = [str(name) for name in rng.choice(TYPES, size=count, replace=False)]
    legitimate: list[str] = []
    if rng.random() < LEGITIMATE_SHARE:
        size = int(rng.integers(1, 3))
        legitimate = [str(name) for name in rng.choice(LEGITIMATE, size=size, replace=False)]

    # Every counterparty is changed at most once, so that effects can't
    # mix.
    suppliers = [str(name) for name in rng.permutation(company.suppliers)]
    monthly = [str(name) for name in rng.permutation(company.monthly)]
    for name in (*legitimate, *planted):
        if name in ("missing_payment", "ended_contract"):
            _change_monthly(company, name, monthly.pop())
        elif name == "balance_mismatch":
            period = month_name(*company.months[int(rng.integers(0, MONTHS))])
            company.periods.append((period, name))
        else:
            _change_supplier(company, name, suppliers.pop())
    return _finish(company, split, number, planted, legitimate)


def _add_normal_payments(company: _Company) -> None:
    rng = company.rng
    services = ("Landlord", "Payroll", "Software service", "Cleaning service", "Phone service")
    for index, party in enumerate(services):
        company.monthly.append(party)
        account, day = company.account(), int(rng.integers(1, 28))
        base = int(
            rng.integers(2_000_000, 6_000_000)
            if party == "Payroll"
            else rng.integers(20_000, 600_000)
        )
        spread = 0.0 if index == 0 else float(rng.uniform(0, 0.05))
        for month in company.months:
            cents = round(base * float(rng.normal(1, spread)))
            reference = f"{party} {month_name(*month)}"
            date = company.working_day(month, day)
            company.payments.append(_Payment(date, "out", party, account, cents, reference))

    # Every three months only: a gap here is normal.
    account, base = company.account(), int(rng.integers(300_000, 1_500_000))
    for month in company.months:
        if month[1] % 3 == 1:
            cents = round(base * float(rng.normal(1, 0.05)))
            date = company.working_day(month, 20)
            reference = f"Tax {month_name(*month)}"
            company.payments.append(_Payment(date, "out", "Tax office", account, cents, reference))

    for number in range(1, 8):
        party = f"Supplier {number}"
        company.suppliers.append(party)
        _add_irregular(company, party, "out", (50_000, 900_000), int(rng.integers(5, 9)))
    for number in range(1, int(rng.integers(4, 7))):
        _add_irregular(
            company, f"Customer {number}", "in", (900_000, 4_000_000), int(rng.integers(5, 10))
        )


def _add_irregular(
    company: _Company, party: str, direction: str, amounts: tuple[int, int], count: int
) -> None:
    rng = company.rng
    account, base = company.account(), int(rng.integers(*amounts))
    spread = float(rng.uniform(0.05, 0.25))
    for _ in range(count):
        month = company.months[int(rng.integers(0, MONTHS))]
        date = company.working_day(month, int(rng.integers(1, 29)))
        cents = round(base * float(np.clip(rng.normal(1, spread), 0.4, 1.6)))
        company.payments.append(
            _Payment(date, direction, party, account, cents, company.invoice())
        )


def _change_monthly(company: _Company, name: str, party: str) -> None:
    payments = company.of(party)
    index = int(company.rng.integers(1, MONTHS - 1))
    if name == "missing_payment":
        company.payments.remove(payments[index])
        company.periods.append((month_name(*company.months[index]), name))
        return
    for payment in payments[index:]:
        company.payments.remove(payment)
    end = dt.date(*company.months[index], 1)
    company.notes.append(
        (end, f"The contract with {party} ended. No more payments from this month.")
    )


def _change_supplier(company: _Company, name: str, party: str) -> None:
    rng = company.rng
    payments = company.of(party)
    payment = payments[int(rng.integers(2, len(payments)))]
    match name:
        case "duplicate_payment" | "second_invoice":
            # Not the last days: the second payment must stay inside the
            # last month.
            payment = payments[int(rng.integers(0, len(payments) - 1))]
            later = payment.date + dt.timedelta(days=int(rng.integers(1, 7)))
            last = dt.date(*company.months[-1], days_in_month(*company.months[-1]))
            while later.weekday() >= 5:
                later += dt.timedelta(days=1)
            if later > last:
                later = payment.date
            copy = _Payment(later, "out", party, payment.account, payment.cents, payment.reference)
            if name == "second_invoice":
                copy.reference = company.invoice()
            else:
                copy.anomaly = name
            company.payments.append(copy)
        case "unusual_amount" | "explained_amount":
            usual = max(other.cents for other in payments)
            payment.cents = round(usual * float(rng.uniform(2.5, 7)))
            if name == "unusual_amount":
                payment.anomaly = name
            else:
                text = f"One-time purchase from {party} approved: {money(payment.cents):.2f} EUR."
                company.notes.append((payment.date - dt.timedelta(days=5), text))
        case "unusual_timing" | "explained_timing":
            days = 5 - payment.date.weekday() + int(rng.integers(0, 2))
            moved = payment.date + dt.timedelta(days=days)
            if moved.month != payment.date.month:
                moved -= dt.timedelta(days=7)
            payment.date = moved
            if name == "unusual_timing":
                payment.anomaly = name
            else:
                text = f"Urgent repair at the weekend by {party}, paid on the same day."
                company.notes.append((moved, text))
        case "changed_account":
            payment.account = company.account()
            payment.anomaly = name
        case "explained_account":
            account = company.account()
            for other in payments:
                if other.date >= payment.date:
                    other.account = account
            text = f"{party} confirmed by phone and letter that its new account is {account}."
            company.notes.append((payment.date - dt.timedelta(days=3), text))
        case _:
            raise ValueError(name)


def _finish(
    company: _Company, split: Split, number: int, planted: list[str], legitimate: list[str]
) -> Case:
    # Ids follow the final order, so they don't show what was added
    # later. In case of equal dates, a duplicate comes after its
    # original.
    company.payments.sort(key=lambda p: (p.date, p.party, p.anomaly is not None, p.reference))
    ids = {id(payment): f"T{index:03d}" for index, payment in enumerate(company.payments, start=1)}
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"in": 0, "out": 0})
    for payment in company.payments:
        totals[payment.date.strftime("%Y-%m")][payment.direction] += payment.cents

    mismatch = {period for period, name in company.periods if name == "balance_mismatch"}
    balance = int(company.rng.integers(5_000_000, 30_000_000))
    balances = []
    for month in company.months:
        period = month_name(*month)
        closing = balance + totals[period]["in"] - totals[period]["out"]
        if period in mismatch:
            sign = 1 if company.rng.random() < 0.5 else -1
            closing += sign * int(company.rng.integers(10_000, 1_000_000))
        balances.append(
            {
                "period": period,
                "opening": money(balance),
                "incoming": money(totals[period]["in"]),
                "outgoing": money(totals[period]["out"]),
                "closing": money(closing),
            }
        )
        balance = closing

    anomalies = [
        {"id": ids[id(payment)], "type": payment.anomaly}
        for payment in company.payments
        if payment.anomaly
    ]
    anomalies += [{"id": period, "type": name} for period, name in sorted(company.periods)]
    case_id = f"a{split.number}-{number:04d}"
    name = company_name(SCENARIO, split, number)
    data = {
        "company": name,
        "balances": balances,
        "transactions": [
            {
                "id": ids[id(payment)],
                "date": payment.date.isoformat(),
                "direction": payment.direction,
                "counterparty": payment.party,
                "account": payment.account,
                "amount": money(payment.cents),
                "reference": payment.reference,
            }
            for payment in company.payments
        ],
        "notes": [
            {"date": date.isoformat(), "text": text} for date, text in sorted(company.notes)
        ],
    }
    tags = [*planted, *legitimate] if planted else ["clean", *legitimate]
    key = CaseKey(
        case_id=case_id,
        company=name,
        question=QUESTION,
        answer={"anomalies": anomalies},
        tags=tuple(tags),
    )
    return Case(CaseInput(case_id=case_id, data=data), key)
