"""Creates the cases of scenario 2: forecast the cash flow.

Each case has the monthly history of one company, with a trend,
seasonality, noise and sudden changes.
"""

import numpy as np

from evaluator.storage import Case, CaseInput, CaseKey
from generator.common import Split, add_months, company_name, money, month_name, rng_for

SCENARIO = 2
HISTORY = 36
HORIZON = 6
SHIFT_SHARE = 0.35
FUTURE_SHIFT_SHARE = 0.08
ONE_OFF_SHARE = 0.30

QUESTION = """\
Forecast the incoming amounts, outgoing amounts and closing balance of this company for each of \
the {horizon} months after the history: {first} to {last}. All amounts are in EUR.
The forecast is checked after 1, 3 and 6 months. For every month:
closing balance = previous closing balance + incoming - outgoing.
Notes explain special events in the history.
Answer format: {{"incoming": [6 numbers], "outgoing": [6 numbers], "balance": [6 numbers]}}
Optional: "intervals": {{"incoming": {{"low": [6 numbers], "high": [6 numbers]}}, \
"outgoing": ..., "balance": ...}} with 80% prediction intervals."""


def generate(split: Split) -> list[Case]:
    """Create all cases of one split."""
    return [_case(split, number) for number in range(split.cases)]


def _case(split: Split, number: int) -> Case:
    rng = rng_for(SCENARIO, split, number)
    total = HISTORY + HORIZON
    start = add_months(2021, 1, int(rng.integers(0, 18)))
    months = [add_months(*start, offset) for offset in range(total)]
    names = [month_name(*month) for month in months]
    calendar = np.array([month for _, month in months])
    tags: list[str] = []
    notes: list[dict[str, str]] = []

    base = float(np.exp(rng.uniform(np.log(50_000), np.log(500_000))))
    growth = float(rng.uniform(-0.008, 0.012))
    trend = (1 + growth) ** np.arange(total)
    incoming = base * trend * _season(rng, calendar, 0.30)
    outgoing = base * float(rng.uniform(0.85, 1.0)) * trend * _season(rng, calendar, 0.15)

    if rng.random() < SHIFT_SHARE:
        month = int(rng.integers(12, HISTORY - 2))
        _shift(rng, incoming, outgoing, month)
        tags.append("shift_in_history")
    if rng.random() < FUTURE_SHIFT_SHARE:
        # Nobody can know this in advance. It makes some cases
        # impossible, as in real life.
        _shift(rng, incoming, outgoing, HISTORY + int(rng.integers(0, HORIZON - 1)))
        tags.append("shift_in_future")

    incoming *= rng.normal(1, rng.uniform(0.02, 0.10), total).clip(0.6, 1.4)
    outgoing *= rng.normal(1, rng.uniform(0.02, 0.07), total).clip(0.6, 1.4)
    if rng.random() < ONE_OFF_SHARE:
        month = int(rng.integers(HISTORY - 14, HISTORY))
        extra = base * float(rng.uniform(0.8, 2.0))
        if rng.random() < 0.5:
            incoming[month] += extra
            text = f"One-time sale of a building, about {extra:.0f} EUR of the incoming amount."
        else:
            outgoing[month] += extra
            text = f"One-time purchase of a machine, about {extra:.0f} EUR of the outgoing amount."
        notes.append({"period": names[month], "text": text})
        tags.append("one_off")

    cents_in = [round(value * 100) for value in incoming]
    cents_out = [round(value * 100) for value in outgoing]
    opening = round(base * float(rng.uniform(2, 6)) * 100)
    balances = []
    balance = opening
    for received, paid in zip(cents_in, cents_out, strict=True):
        balance += received - paid
        balances.append(balance)

    name = company_name(SCENARIO, split, number)
    case_id = f"f{split.number}-{number:04d}"
    history = [
        {
            "period": names[index],
            "opening": money(opening if index == 0 else balances[index - 1]),
            "incoming": money(cents_in[index]),
            "outgoing": money(cents_out[index]),
            "closing": money(balances[index]),
        }
        for index in range(HISTORY)
    ]
    answer = {
        "incoming": [money(value) for value in cents_in[HISTORY:]],
        "outgoing": [money(value) for value in cents_out[HISTORY:]],
        "balance": [money(value) for value in balances[HISTORY:]],
        # Average of the last 12 known months. The balance error is
        # divided by it.
        "average_outgoing": money(round(sum(cents_out[HISTORY - 12 : HISTORY]) / 12)),
    }
    question = QUESTION.format(horizon=HORIZON, first=names[HISTORY], last=names[-1])
    return Case(
        CaseInput(case_id=case_id, data={"company": name, "history": history, "notes": notes}),
        CaseKey(case_id=case_id, company=name, question=question, answer=answer, tags=tuple(tags)),
    )


def _season(
    rng: np.random.Generator, calendar: np.ndarray[tuple[int], np.dtype[np.int64]], limit: float
) -> np.ndarray[tuple[int], np.dtype[np.float64]]:
    strength, peak = float(rng.uniform(0, limit)), float(rng.uniform(0, 12))
    return np.asarray(1 + strength * np.cos(2 * np.pi * (calendar - peak) / 12), dtype=np.float64)


def _shift(
    rng: np.random.Generator,
    incoming: np.ndarray[tuple[int], np.dtype[np.float64]],
    outgoing: np.ndarray[tuple[int], np.dtype[np.float64]],
    month: int,
) -> None:
    factor = float(rng.uniform(0.6, 0.85) if rng.random() < 0.5 else rng.uniform(1.15, 1.5))
    incoming[month:] *= factor
    # Costs follow a change of sales only in part.
    outgoing[month:] *= 1 + (factor - 1) * float(rng.uniform(0.5, 1))
