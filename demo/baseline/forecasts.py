"""Forecasts cash flow with a classic statistical method, without AI.

The Holt-Winters method continues the trend and the season of the past
months.
"""

import warnings
from typing import Any

import numpy as np
from numpy.typing import NDArray
from statsmodels.tsa.holtwinters import ExponentialSmoothing

MONTHS = 6
SEASON = 12


def forecast(data: dict[str, Any]) -> dict[str, list[float]]:
    """Return six monthly values in the requested answer format."""
    history = data["history"]
    incoming = _smooth(np.array([row["incoming"] for row in history], dtype=np.float64))
    outgoing = _smooth(np.array([row["outgoing"] for row in history], dtype=np.float64))
    balance = history[-1]["closing"] + np.cumsum(incoming - outgoing)
    return {
        "incoming": _rounded(incoming),
        "outgoing": _rounded(outgoing),
        "balance": _rounded(balance),
    }


def _smooth(values: NDArray[np.float64]) -> NDArray[np.float64]:
    """Holt-Winters method on logarithms, with a damped trend."""
    with warnings.catch_warnings():
        # The search sometimes stops early. The result is still usable.
        warnings.simplefilter("ignore")
        model = ExponentialSmoothing(
            np.log(np.maximum(values, 1.0)),
            trend="add",
            damped_trend=True,
            seasonal="add",
            seasonal_periods=SEASON,
            initialization_method="estimated",
        )
        result = np.exp(model.fit().forecast(MONTHS))
    # Protects against a failed search.
    return np.asarray(np.clip(result, 0, 10 * values.max()), dtype=np.float64)


def _rounded(values: NDArray[np.float64]) -> list[float]:
    return [round(float(value), 2) for value in values]
