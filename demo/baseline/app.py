"""Web server of the baseline system.

It gets a case over HTTP, chooses the rules or the forecast method, and
returns the answer with a short explanation.
"""

from collections import Counter
from typing import Any

from fastapi import FastAPI

from demo.baseline.anomalies import find_anomalies
from demo.baseline.forecasts import forecast
from demo.contract import Request, Response, Usage, scenario

FREE = Usage(model="none", input_tokens=0, output_tokens=0, cost_usd=0.0)


def answer_case(request: Request) -> Response:
    """Answer one case without AI."""
    if scenario(request.data) == "anomalies":
        found = find_anomalies(request.data)
        return Response(
            answer={"anomalies": found}, explanation=_explain_anomalies(found), usage=FREE
        )
    result = forecast(request.data)
    return Response(answer=dict(result), explanation=_explain_forecast(request.data), usage=FREE)


def _explain_anomalies(found: list[dict[str, str]]) -> str:
    if not found:
        return "All payments and balances follow the rules, so there are no anomalies."
    counts = Counter(item["type"] for item in found)
    listed = ", ".join(f"{kind} ({count})" for kind, count in sorted(counts.items()))
    return f"Fixed rules for each anomaly type found: {listed}. Notes were not used."


def _explain_forecast(data: dict[str, Any]) -> str:
    return (
        f"The forecast continues the level, trend and yearly season of the last "
        f"{len(data['history'])} months. The balance follows from incoming minus outgoing."
    )


def create_app() -> FastAPI:
    """Create the service."""
    app = FastAPI(title="Baseline", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/answer")
    def answer(request: Request) -> Response:
        return answer_case(request)

    return app
