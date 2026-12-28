"""Connects to real AI providers.

There is one adapter for the Claude API and one for providers with an
API like the one of OpenAI. Each translates our request and the
provider's reply.
"""

import os
from typing import Any

import anthropic
import httpx2
from pydantic import BaseModel, ValidationError

from evaluator.ai.types import AIRequest, Finish, ModelConfig, ProviderError, RawReply

_FINISH: dict[str | None, Finish] = {
    "end_turn": "complete",
    "stop": "complete",
    "refusal": "refused",
    "content_filter": "refused",
    "max_tokens": "too_long",
    "length": "too_long",
}


def _status_error(status: int, detail: str) -> ProviderError:
    # 4xx and "overloaded" (529) were rejected before any work was done.
    # After other server errors, the request may have been processed and
    # charged.
    return ProviderError(
        f"The AI provider answered with status {status}{detail}",
        retryable=status in (408, 409, 429) or status >= 500,
        charged=status >= 500 and status != 529,
    )


def _api_key(model: ModelConfig) -> str:
    key = os.environ.get(model.api_key_env, "")
    if not key:
        raise ProviderError(f"{model.api_key_env} is not set", retryable=False, charged=False)
    return key


class AnthropicAdapter:
    """Claude API through the official client."""

    def __init__(self, http: httpx2.AsyncClient, timeout: float) -> None:
        """Use a shared HTTP client and a timeout in seconds."""
        self._http = http
        self._timeout = timeout

    async def complete(
        self, name: str, model: ModelConfig, request: AIRequest, max_output_tokens: int
    ) -> RawReply:
        """Send one request.

        Temperature is never sent: current models reject custom values.
        """
        client = anthropic.AsyncAnthropic(
            api_key=_api_key(model),
            base_url=model.base_url,
            # Every attempt must be reserved in the budget first.
            max_retries=0,
            timeout=self._timeout,
            http_client=self._http,
        )
        output: Any = {"format": {"type": "json_schema", "schema": request.output_schema}}
        if model.effort:
            output["effort"] = model.effort
        messages: Any = [{"role": m.role, "content": m.content} for m in request.messages]
        try:
            message = await client.messages.create(
                model=name,
                max_tokens=max_output_tokens,
                system=request.system,
                messages=messages,
                output_config=output,
            )
        except anthropic.APIStatusError as error:
            raise _status_error(error.status_code, f" ({error.type})") from None
        except anthropic.APIConnectionError as error:
            raise ProviderError(
                f"No answer from the AI provider: {type(error).__name__}",
                retryable=True,
                charged=True,
            ) from None
        except (anthropic.AnthropicError, ValueError) as error:
            raise ProviderError(
                f"Unreadable answer from the AI provider: {type(error).__name__}",
                retryable=True,
                charged=True,
            ) from None
        # The answer can start with thinking blocks. The JSON is in the
        # last text block.
        texts = [block.text for block in message.content if block.type == "text"]
        usage = message.usage
        cached = (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
        return RawReply(
            texts[-1] if texts else "",
            usage.input_tokens + cached,
            usage.output_tokens,
            _FINISH.get(message.stop_reason, "invalid"),
        )


class _ChatMessage(BaseModel):
    content: str | None = None
    refusal: str | None = None


class _Choice(BaseModel):
    message: _ChatMessage
    finish_reason: str | None = None


class _ChatUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class _ChatReply(BaseModel):
    choices: list[_Choice]
    usage: _ChatUsage


class OpenAICompatibleAdapter:
    """Any provider with the /chat/completions interface."""

    def __init__(self, http: httpx2.AsyncClient, timeout: float) -> None:
        """Use a shared HTTP client and a timeout in seconds."""
        self._http = http
        self._timeout = timeout

    async def complete(
        self, name: str, model: ModelConfig, request: AIRequest, max_output_tokens: int
    ) -> RawReply:
        """Send one request."""
        body: dict[str, Any] = {
            "model": name,
            "max_completion_tokens": max_output_tokens,
            "messages": [
                {"role": "system", "content": request.system},
                *(message.model_dump() for message in request.messages),
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": request.output_schema},
            },
        }
        if model.effort:
            body["reasoning_effort"] = model.effort
        try:
            response = await self._http.post(
                f"{model.base_url.rstrip('/')}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {_api_key(model)}"},
                timeout=self._timeout,
            )
        except httpx2.HTTPError as error:
            raise ProviderError(
                f"No answer from the AI provider: {type(error).__name__}",
                retryable=True,
                charged=True,
            ) from None
        if response.status_code != 200:
            raise _status_error(response.status_code, "")
        try:
            reply = _ChatReply.model_validate_json(response.content)
        except ValidationError:
            reply = None
        if reply is None or not reply.choices:
            raise ProviderError(
                "Unreadable answer from the AI provider", retryable=True, charged=True
            )
        choice = reply.choices[0]
        finish: Finish = (
            "refused" if choice.message.refusal else _FINISH.get(choice.finish_reason, "invalid")
        )
        return RawReply(
            choice.message.content or "",
            reply.usage.prompt_tokens,
            reply.usage.completion_tokens,
            finish,
        )
