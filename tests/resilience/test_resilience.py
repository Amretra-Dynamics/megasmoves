from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
import openai
import pytest

from megas.models.provider import ModelProvider, parse_tool_arguments


def _fake_stream(chunks: list[Any]):
    async def _gen():
        for c in chunks:
            yield c

    return _gen()


class _FlakyCompletions:
    def __init__(self, behaviors: list[Any]) -> None:
        self.behaviors = behaviors
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        action = self.behaviors.pop(0)
        if isinstance(action, Exception):
            raise action
        return action


@pytest.mark.asyncio
async def test_provider_retries_429_adapts_400_and_compacts_context() -> None:
    req = httpx.Request("POST", "http://localhost:4000/v1/chat/completions")
    err_429 = openai.RateLimitError("rate limited", response=httpx.Response(429, request=req), body={})
    err_400_tok = openai.BadRequestError("unsupported parameter max_completion_tokens", response=httpx.Response(400, request=req), body={})
    err_400_so = openai.BadRequestError("unsupported field stream_options", response=httpx.Response(400, request=req), body={})
    err_400_ctx = openai.BadRequestError("prompt is too long: maximum context length exceeded", response=httpx.Response(400, request=req), body={})
    ok_chunk = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20, prompt_tokens_details=SimpleNamespace(cached_tokens=50)),
        choices=[SimpleNamespace(delta=SimpleNamespace(content="OK", reasoning_content=None, tool_calls=None, model_extra={}), finish_reason="stop")],
    )
    fake = _FlakyCompletions([err_429, err_400_tok, err_400_so, err_400_ctx, _fake_stream([ok_chunk])])
    client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    prov = ModelProvider(model_name="gemini-helium", base_url="http://localhost:4000/v1", api_key="dummy-local", client=client)
    prov.retry_gate.minimum = 0.01  # fast test backoff
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {"role": "tool", "tool_call_id": "t1", "content": "X" * 5000},
    ]
    reply = await prov.complete(msgs, [], reserve_sec=10.0)
    assert reply.text == "OK"
    assert prov.token_limit_param == "max_tokens"
    assert prov.send_stream_options is False
    assert len(msgs[2]["content"]) < 1000  # compacted
    assert prov.accounting.input_tokens == 100 and prov.accounting.cache_read_tokens == 50


def test_parse_invalid_tool_arguments_recovers_cleanly() -> None:
    call = {"arguments": "{not valid json"}
    res = parse_tool_arguments(call)
    assert isinstance(res, str) and "invalid JSON" in res
    assert call["arguments"] == "{}"


@pytest.mark.asyncio
async def test_provider_honors_retry_after_header_and_extended_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    async def _fake_sleep(secs: float) -> None:
        sleeps.append(secs)

    monkeypatch.setattr("megas.models.provider.asyncio.sleep", _fake_sleep)
    req = httpx.Request("POST", "http://localhost:4000/v1/chat/completions")
    err_429 = openai.RateLimitError(
        "rate limited",
        response=httpx.Response(429, headers={"Retry-After": "45"}, request=req),
        body={},
    )
    ok_chunk = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, prompt_tokens_details=None),
        choices=[SimpleNamespace(delta=SimpleNamespace(content="OK", reasoning_content=None, tool_calls=None, model_extra={}), finish_reason="stop")],
    )
    fake = _FlakyCompletions([err_429, _fake_stream([ok_chunk])])
    client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    prov = ModelProvider(model_name="gemini-helium", base_url="http://localhost:4000/v1", api_key="dummy-local", client=client)
    assert prov.retry_gate.max_retries == 8
    reply = await prov.complete([{"role": "user", "content": "hi"}], [], reserve_sec=10.0)
    assert reply.text == "OK"
    assert sleeps == [45.0]


@pytest.mark.asyncio
async def test_provider_fails_fast_on_daily_quota_429(monkeypatch: pytest.MonkeyPatch) -> None:
    from megas.models.provider import ModelBadRequest

    sleeps: list[float] = []

    async def _fake_sleep(secs: float) -> None:
        sleeps.append(secs)

    monkeypatch.setattr("megas.models.provider.asyncio.sleep", _fake_sleep)
    req = httpx.Request("POST", "http://localhost:4000/v1/chat/completions")
    err_daily = openai.RateLimitError(
        "GenerateRequestsPerDayPerProjectPerModel-FreeTier exceeded",
        response=httpx.Response(429, request=req),
        body={},
    )
    client = SimpleNamespace(chat=SimpleNamespace(completions=_FlakyCompletions([err_daily])))
    prov = ModelProvider(model_name="gemini-3-flash-preview", base_url="http://localhost:4000/v1", api_key="dummy", client=client)
    with pytest.raises(ModelBadRequest, match="Daily quota exhausted"):
        await prov.complete([{"role": "user", "content": "hi"}], [], reserve_sec=10.0)
    assert sleeps == []
