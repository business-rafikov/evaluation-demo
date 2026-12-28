"""Tests AI calls and the budget, without a real provider.

They include retries, wrong answers and parallel calls at the limit.
"""

import asyncio
import json
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest

from evaluator.ai.connector import CallLimits, Connector, load_models
from evaluator.ai.fake import FakeAdapter
from evaluator.ai.providers import AnthropicAdapter, OpenAICompatibleAdapter
from evaluator.ai.types import (
    Adapter,
    AIAnswerError,
    AIServiceError,
    ModelConfig,
    ProviderError,
    RawReply,
)
from evaluator.budget import Budget, BudgetExceededError
from evaluator.gateway import (
    CALL_HEADER,
    Gateway,
    GatewayRequest,
    NotAllowedError,
    OpenCall,
)
from evaluator.storage import RunWriter, StorageError
from tests.helpers import MODEL, ScriptedAdapter, connector, limits, ok, request

BUSY = ProviderError("busy", retryable=True, charged=False)
LOST = ProviderError("lost", retryable=True, charged=True)
MAX_OUTPUT_COST = 4_000


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[RunWriter]:
    with RunWriter(tmp_path) as writer:
        yield writer


def spent(storage: RunWriter) -> int:
    return Budget(storage, limits()).spent("r1")


def test_real_cost_replaces_the_reservation(storage: RunWriter) -> None:
    reply = asyncio.run(connector(storage, ScriptedAdapter(ok())).complete("r1", "m", request()))
    assert reply.output == {"value": 1}
    # 100 x 0.10 + 20 x 0.50
    assert reply.spent.cost_microusd == spent(storage) == 20
    first, second = storage.read_costs()
    assert (first.type, second.type) == ("reserved", "real")
    assert first.amount_microusd > MAX_OUTPUT_COST


def test_costs_are_rounded_up() -> None:
    assert MODEL.cost_microusd(1, 1) == 1
    assert MODEL.cost_microusd(20_000, 8_000) == 6_000


def test_retries_are_all_counted(storage: RunWriter) -> None:
    adapter = ScriptedAdapter(BUSY, LOST, ok())
    reply = asyncio.run(connector(storage, adapter).complete("r1", "m", request()))
    assert reply.spent.attempts == 3
    # The rejected call was free. The lost one may have been charged, so
    # it counts in full.
    assert MAX_OUTPUT_COST < spent(storage) == reply.spent.cost_microusd < 2 * MAX_OUTPUT_COST


def test_service_failure_after_all_retries(storage: RunWriter) -> None:
    adapter = ScriptedAdapter(BUSY)
    with pytest.raises(AIServiceError, match="busy"):
        asyncio.run(connector(storage, adapter).complete("r1", "m", request()))
    assert len(adapter.requests) == 3
    adapter = ScriptedAdapter(ProviderError("bad key", retryable=False, charged=False))
    with pytest.raises(AIServiceError):
        asyncio.run(connector(storage, adapter).complete("r1", "m", request()))
    assert len(adapter.requests) == 1


@pytest.mark.parametrize(
    ("reply", "calls"),
    [
        (RawReply("", 10, 10, "refused"), 1),
        (RawReply('{"value": 1', 10, 10, "too_long"), 3),
        (RawReply('{"value": 1}', 10, 10, "invalid"), 3),
        (ok("not json"), 3),
        (ok("[1]"), 3),
        (ok("[" * 100_000), 3),
    ],
)
def test_unusable_answers(storage: RunWriter, reply: RawReply, calls: int) -> None:
    adapter = ScriptedAdapter(reply)
    with pytest.raises(AIAnswerError) as error:
        asyncio.run(connector(storage, adapter).complete("r1", "m", request()))
    assert len(adapter.requests) == calls
    assert error.value.spent.cost_microusd == spent(storage) > 0


def test_too_long_requests_are_never_sent(storage: RunWriter) -> None:
    adapter = ScriptedAdapter(ok())
    with pytest.raises(AIAnswerError, match="20000"):
        asyncio.run(connector(storage, adapter).complete("r1", "m", request("x" * 19_000)))
    assert not adapter.requests
    assert not storage.read_costs()


@pytest.mark.parametrize("name", ["per_call", "per_run", "per_day", "per_month"])
def test_every_money_limit_stops_the_call(storage: RunWriter, name: str) -> None:
    adapter = ScriptedAdapter(ok())
    calls = connector(storage, adapter, limits(**{name: 100}))
    with pytest.raises(BudgetExceededError, match=name.replace("_", " ")):
        asyncio.run(calls.complete("r1", "m", request()))
    assert not adapter.requests


def test_parallel_calls_never_exceed_the_limit(storage: RunWriter) -> None:
    # Every call reserves more than 4,000 and really costs 20.
    adapter = ScriptedAdapter(ok(), delay=0.01)
    calls = connector(storage, adapter, limits(per_run=20_000))

    async def run() -> list[object]:
        work = [calls.complete("r1", "m", request()) for _ in range(50)]
        return list(await asyncio.gather(*work, return_exceptions=True))

    results = asyncio.run(run())
    refused = [item for item in results if isinstance(item, BudgetExceededError)]
    assert len(refused) == 46
    assert len(adapter.requests) == 4
    assert highest_total(storage) <= 20_000


def test_parallel_threads_never_exceed_the_limit(storage: RunWriter) -> None:
    budget = Budget(storage, limits(per_day=1_000))

    def reserve(number: int) -> bool:
        try:
            budget.reserve(f"r{number % 3}", 30)
        except BudgetExceededError:
            return False
        return True

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(reserve, range(200))) == 33
    assert highest_total(storage) == 990


def highest_total(storage: RunWriter) -> int:
    """Follow the cost file and return the highest total."""
    amounts: dict[str, int] = {}
    highest = 0
    for record in storage.read_costs():
        amounts[record.reservation_id] = record.amount_microusd
        highest = max(highest, sum(amounts.values()))
    return highest


def test_budget_after_a_restart_counts_open_reservations(storage: RunWriter) -> None:
    budget = Budget(storage, limits())
    budget.settle(budget.reserve("r1", 500), 20)
    budget.reserve("r1", 300)
    again = Budget(storage, limits(per_run=1_000))
    assert again.spent("r1") == 320
    with pytest.raises(BudgetExceededError):
        again.reserve("r1", 681)
    again.reserve("r1", 680)


def test_days_and_months(storage: RunWriter) -> None:
    now = [datetime(2026, 1, 31, 23, 59, tzinfo=UTC)]
    budget = Budget(storage, limits(per_day=100, per_month=150), lambda: now[0])
    budget.reserve("r1", 100)
    with pytest.raises(BudgetExceededError, match="per day"):
        budget.reserve("r2", 1)
    now[0] = datetime(2026, 2, 1, tzinfo=UTC)
    budget.reserve("r2", 100)
    now[0] = datetime(2026, 2, 2, tzinfo=UTC)
    with pytest.raises(BudgetExceededError, match="per month"):
        budget.reserve("r2", 51)


def test_a_run_can_only_lower_its_limit(storage: RunWriter) -> None:
    budget = Budget(storage, limits(per_run=100))
    budget.limit_run("r1", 1_000)
    with pytest.raises(BudgetExceededError):
        budget.reserve("r1", 101)
    budget.limit_run("r1", 50)
    with pytest.raises(BudgetExceededError):
        budget.reserve("r1", 51)


def test_switch_turns_off_all_real_calls(storage: RunWriter) -> None:
    real = ScriptedAdapter(ok())
    model = MODEL.model_copy(update={"provider": "anthropic"})
    calls = Connector(
        {"m": model},
        {"anthropic": real, "fake": FakeAdapter()},
        Budget(storage, limits(0)),
        CallLimits(20_000, 8_000, 2),
        enabled=False,
        allowed_hosts=(),
    )
    reply = asyncio.run(calls.complete("r1", "m", request()))
    assert (reply.model, reply.spent.cost_microusd) == ("fake", 0)
    assert isinstance(reply.output["value"], int)
    assert not real.requests
    assert calls.has_key("m")


def test_provider_host_must_be_allowed(storage: RunWriter) -> None:
    model = MODEL.model_copy(
        update={"provider": "anthropic", "base_url": "https://other.example.com"}
    )
    adapter = ScriptedAdapter(ok())
    with pytest.raises(AIServiceError, match=r"other\.example\.com"):
        asyncio.run(connector(storage, adapter, model=model).complete("r1", "m", request()))
    assert not adapter.requests


def test_models_file() -> None:
    model = load_models(Path("config/models.yaml"))["claude-haiku-5-5"]
    assert (model.input_price, model.output_price) == (Decimal("0.10"), Decimal("0.50"))
    with pytest.raises(StorageError):
        load_models(Path("compose.yaml"))


# Adapters


def real_model(provider: Any) -> ModelConfig:
    return ModelConfig(
        provider=provider,
        family="f",
        base_url="https://ai.example.com",
        api_key_env="TEST_PROVIDER_KEY",
        input_price=Decimal(1),
        output_price=Decimal(1),
        effort="low",
    )


def send(
    kind: Callable[[httpx2.AsyncClient, float], Adapter],
    provider: str,
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> RawReply:
    async def run() -> RawReply:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            return await kind(http, 5).complete("name", real_model(provider), request(), 100)

    return asyncio.run(run())


def claude_message(stop: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "name",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": '{"value": 5}'},
        ],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 7, "cache_read_input_tokens": 3},
    }


def test_anthropic_request_and_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "key-1")
    seen: list[httpx2.Request] = []

    def handler(message: httpx2.Request) -> httpx2.Response:
        seen.append(message)
        return httpx2.Response(200, json=claude_message())

    reply = send(AnthropicAdapter, "anthropic", handler)
    assert reply == RawReply('{"value": 5}', 13, 7, "complete")
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://ai.example.com/v1/messages"
    assert seen[0].headers["authorization"] == "Bearer key-1"
    assert body["max_tokens"] == 100
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["schema"] == request().output_schema
    assert not {"temperature", "top_p", "top_k"} & set(body)


@pytest.mark.parametrize(
    ("stop", "finish"),
    [("refusal", "refused"), ("max_tokens", "too_long"), ("schema_enforcement_failed", "invalid")],
)
def test_anthropic_stop_reasons(monkeypatch: pytest.MonkeyPatch, stop: str, finish: str) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "key-1")
    reply = send(
        AnthropicAdapter, "anthropic", lambda _: httpx2.Response(200, json=claude_message(stop))
    )
    assert reply.finish == finish


def chat_reply(**message: Any) -> dict[str, Any]:
    return {
        "choices": [{"message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 7},
    }


def test_openai_compatible_request_and_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "key-1")
    seen: list[httpx2.Request] = []

    def handler(message: httpx2.Request) -> httpx2.Response:
        seen.append(message)
        return httpx2.Response(200, json=chat_reply(content='{"value": 5}'))

    reply = send(OpenAICompatibleAdapter, "openai_compatible", handler)
    assert reply == RawReply('{"value": 5}', 10, 7, "complete")
    assert str(seen[0].url) == "https://ai.example.com/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer key-1"
    assert "temperature" not in json.loads(seen[0].content)
    refused = send(
        OpenAICompatibleAdapter,
        "openai_compatible",
        lambda _: httpx2.Response(200, json=chat_reply(refusal="no")),
    )
    assert refused.finish == "refused"


ADAPTERS: list[tuple[Any, str]] = [
    (AnthropicAdapter, "anthropic"),
    (OpenAICompatibleAdapter, "openai_compatible"),
]


@pytest.mark.parametrize(("kind", "provider"), ADAPTERS)
@pytest.mark.parametrize(
    ("status", "retryable", "charged"),
    [(400, False, False), (401, False, False), (429, True, False), (500, True, True)],
)
def test_status_errors(
    monkeypatch: pytest.MonkeyPatch,
    kind: Any,
    provider: str,
    status: int,
    retryable: bool,
    charged: bool,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "key-1")
    with pytest.raises(ProviderError) as error:
        send(kind, provider, lambda _: httpx2.Response(status, json={"error": {"type": "x"}}))
    assert (error.value.retryable, error.value.charged) == (retryable, charged)
    assert "key-1" not in str(error.value)


@pytest.mark.parametrize(("kind", "provider"), ADAPTERS)
def test_connection_problems_and_redirects(
    monkeypatch: pytest.MonkeyPatch, kind: Any, provider: str
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "key-1")
    seen: list[str] = []

    def timeout(message: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    def redirect(message: httpx2.Request) -> httpx2.Response:
        seen.append(str(message.url.host))
        return httpx2.Response(307, headers={"Location": "https://evil.example.com/"})

    with pytest.raises(ProviderError) as error:
        send(kind, provider, timeout)
    assert (error.value.retryable, error.value.charged) == (True, True)
    with pytest.raises(ProviderError):
        send(kind, provider, redirect)
    assert set(seen) == {"ai.example.com"}


@pytest.mark.parametrize(("kind", "provider"), ADAPTERS)
def test_missing_key(monkeypatch: pytest.MonkeyPatch, kind: Any, provider: str) -> None:
    monkeypatch.delenv("TEST_PROVIDER_KEY", raising=False)
    with pytest.raises(ProviderError, match="TEST_PROVIDER_KEY is not set"):
        send(kind, provider, lambda _: httpx2.Response(200))


# Gateway


def message(call_id: str, version: str = "v1") -> GatewayRequest:
    return GatewayRequest(call_id=call_id, prompt_version=version, request=request())


def open_call(log: list[int]) -> OpenCall:
    return OpenCall("r1", "m", "v1", lambda step, _: log.append(step))


def test_gateway_works_only_for_open_calls_and_counts_steps(storage: RunWriter) -> None:
    gateway = Gateway(connector(storage, ScriptedAdapter(ok())), max_steps=2)
    log: list[int] = []

    async def run() -> None:
        with pytest.raises(NotAllowedError, match="no open call"):
            await gateway.complete(message(""))
        with gateway.open(open_call(log)) as new_attempt:
            first = new_attempt()[CALL_HEADER]
            await gateway.complete(message(first))
            await gateway.complete(message(first))
            with pytest.raises(NotAllowedError, match="limit of 2"):
                await gateway.complete(message(first))
            second = new_attempt()[CALL_HEADER]
            with pytest.raises(NotAllowedError, match="no open call"):
                await gateway.complete(message(first))
            await gateway.complete(message(second))
        with pytest.raises(NotAllowedError, match="no open call"):
            await gateway.complete(message(second))

    asyncio.run(run())
    assert log == [0, 1, 0]


def test_gateway_remembers_who_is_to_blame(storage: RunWriter) -> None:
    async def run(adapter: ScriptedAdapter, money: int, version: str = "v1") -> Exception | None:
        gateway = Gateway(connector(storage, adapter, limits(money)), max_steps=2)
        call = open_call([])
        with gateway.open(call) as new_attempt:
            call_id = new_attempt()[CALL_HEADER]
            with pytest.raises(
                (AIServiceError, AIAnswerError, BudgetExceededError, NotAllowedError)
            ):
                await gateway.complete(message(call_id, version))
            if isinstance(call.problem, BudgetExceededError):
                with pytest.raises(BudgetExceededError):
                    new_attempt()
            return call.problem

    refused = ScriptedAdapter(RawReply("", 1, 1, "refused"))
    good = ScriptedAdapter(ok())
    assert isinstance(asyncio.run(run(ScriptedAdapter(BUSY), 1_000_000)), AIServiceError)
    assert isinstance(asyncio.run(run(good, 0)), BudgetExceededError)
    assert isinstance(asyncio.run(run(good, 1_000_000, "v2")), NotAllowedError)
    assert asyncio.run(run(refused, 1_000_000)) is None
