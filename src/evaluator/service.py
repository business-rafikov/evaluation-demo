"""Creates all parts of the service and connects them.

This is the only place that decides which parts work together, for
example which AI adapters exist. Tests use it to replace parts.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx2

from evaluator.ai.connector import CallLimits, Connector, load_models
from evaluator.ai.fake import FakeAdapter
from evaluator.ai.providers import AnthropicAdapter, OpenAICompatibleAdapter
from evaluator.ai.types import Adapter
from evaluator.budget import Budget, MoneyLimits
from evaluator.config import Settings
from evaluator.engine import Engine
from evaluator.gateway import Gateway
from evaluator.storage import CaseStore, RunWriter
from evaluator.systems import JsonClient

# The longest time for one AI call. Thinking models can need minutes.
AI_TIMEOUT_SECONDS = 300.0


@dataclass(frozen=True)
class Service:
    """The parts that the API needs."""

    engine: Engine
    gateway: Gateway


@asynccontextmanager
async def open_service(
    settings: Settings,
    storage: RunWriter,
    adapters: Mapping[str, Adapter] | None = None,
    systems: httpx2.AsyncBaseTransport | None = None,
) -> AsyncIterator[Service]:
    """Build the service.

    adapters and systems: replace providers and systems in tests.
    """
    limits = MoneyLimits(
        per_call=settings.max_cost_per_call_microusd,
        per_run=settings.max_cost_per_run_microusd,
        per_day=settings.daily_budget_microusd,
        per_month=settings.monthly_budget_microusd,
    )
    # Tested systems are reached directly. Only the AI provider may need
    # a proxy.
    async with (
        httpx2.AsyncClient(
            trust_env=False, follow_redirects=False, transport=systems
        ) as systems_http,
        httpx2.AsyncClient(follow_redirects=False) as provider_http,
    ):
        budget = Budget(storage, limits)
        connector = Connector(
            load_models(Path(settings.models_file)),
            adapters
            or {
                "fake": FakeAdapter(),
                "anthropic": AnthropicAdapter(provider_http, AI_TIMEOUT_SECONDS),
                "openai_compatible": OpenAICompatibleAdapter(provider_http, AI_TIMEOUT_SECONDS),
            },
            budget,
            CallLimits(
                settings.max_input_tokens, settings.max_output_tokens, settings.max_retries
            ),
            enabled=settings.ai_enabled,
            allowed_hosts=settings.allowed_hosts,
        )
        gateway = Gateway(connector, settings.max_agent_steps)
        client = JsonClient(
            systems_http,
            settings.allowed_hosts,
            max_response_bytes=settings.max_response_bytes,
            max_retries=settings.max_retries,
        )
        cases = CaseStore(Path(settings.dataset_dir), Path(settings.evaluation_dir))
        engine = Engine(settings, storage, cases, connector, budget, gateway, client)
        try:
            yield Service(engine, gateway)
        finally:
            await engine.close()
