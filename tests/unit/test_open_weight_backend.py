# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Tests for the reusable open-weight inference backend and endpoint security policy."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from megas.models.open_weight import (
    EndpointPolicyError,
    KNOWN_OPEN_WEIGHT_PROFILES,
    OpenWeightBackendConfig,
    OpenWeightProvider,
    classify_failure,
    validate_open_weight_endpoint,
)
from megas.models.provider import ModelBadRequest, StreamCutError


def test_endpoint_policy_blocks_tunnels_remote_http_and_empty_keys() -> None:
    validate_open_weight_endpoint("http://127.0.0.1:8000/v1", "sk-test-123")
    validate_open_weight_endpoint("http://localhost:8000/v1", "sk-test-123")

    with pytest.raises(EndpointPolicyError, match="tunnel"):
        validate_open_weight_endpoint("https://abc-123.trycloudflare.com/v1", "sk-test-123", allow_remote=True)

    with pytest.raises(EndpointPolicyError, match="tunnel"):
        validate_open_weight_endpoint("https://foo.ngrok-free.app/v1", "sk-test-123", allow_remote=True)

    with pytest.raises(EndpointPolicyError, match="Non-loopback"):
        validate_open_weight_endpoint("http://10.0.0.5:8000/v1", "sk-test-123", allow_remote=False)

    with pytest.raises(EndpointPolicyError, match="HTTPS"):
        validate_open_weight_endpoint("http://inference.example.org/v1", "sk-test-123", allow_remote=True)

    for bad_key in ("", "none", "None", "   "):
        with pytest.raises(EndpointPolicyError, match="api_key"):
            validate_open_weight_endpoint("http://127.0.0.1:8000/v1", bad_key)


def test_known_profiles_and_ple_eligibility_boundaries() -> None:
    q38 = KNOWN_OPEN_WEIGHT_PROFILES["Qwen/Qwen3.8-27B"]
    q4_bf16 = KNOWN_OPEN_WEIGHT_PROFILES["Qwen/Qwen4-35B-A3B"]
    q4_fp8 = KNOWN_OPEN_WEIGHT_PROFILES["Qwen/Qwen4-35B-A3B-FP8"]
    assert q38.ple_stage2_eligible is False
    assert q4_bf16.ple_stage2_eligible is False
    assert q4_fp8.ple_stage2_eligible is False
    assert q38.tpu_v5e_8_status == "verified_community_baseline"
    assert q4_fp8.tpu_v5e_8_status == "incompatible_v5e_no_native_fp8"
    assert q4_bf16.weights_gib > 100.0


def test_failure_classification_separates_domains() -> None:
    assert classify_failure(sim_error="singular matrix") == "simulation"
    assert classify_failure(tool_error="schema mismatch") == "harness"
    assert classify_failure(invalid_tool_json=True) == "model"
    assert classify_failure(wrong_answer=True) == "model"
    assert classify_failure(StreamCutError("eof")) == "runtime_backend"
    assert classify_failure(ModelBadRequest("bad")) == "runtime_backend"
    assert classify_failure(EndpointPolicyError("tunnel")) == "harness"


def test_open_weight_provider_request_kwargs_and_streaming_mock() -> None:
    class _FakeStream:
        def __init__(self, chunks):
            self._chunks = iter(chunks)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._chunks)
            except StopIteration:
                raise StopAsyncIteration

    captured = {}

    class _FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return _FakeStream([
                SimpleNamespace(
                    usage=None,
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="6.0 V", reasoning_content=None, tool_calls=None), finish_reason=None)],
                ),
                SimpleNamespace(
                    usage=SimpleNamespace(prompt_tokens=42, completion_tokens=7, prompt_tokens_details=None),
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="", reasoning_content=None, tool_calls=None), finish_reason="stop")],
                ),
            ])

    class _FakeModels:
        async def list(self):
            return SimpleNamespace(data=[SimpleNamespace(id="qwen3.8-27b")])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()), models=_FakeModels())
    cfg = OpenWeightBackendConfig(
        model_id="Qwen/Qwen3.8-27B",
        base_url="http://127.0.0.1:8000/v1",
        api_key="sk-local-ephemeral",
        enable_thinking=False,
    )
    provider = OpenWeightProvider(cfg, client=fake_client)
    health = asyncio.run(provider.health_check())
    assert health["ok"] is True
    assert health["served_model_match"] is True

    reply = asyncio.run(provider.complete([{"role": "user", "content": "divider?"}], []))
    assert reply.text == "6.0 V"
    assert reply.prompt_tokens == 42
    assert reply.completion_tokens == 7
    assert captured["max_tokens"] == 4096
    assert captured["extra_body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_effort" not in captured
    assert provider.describe()["loopback_only"] is True
    assert provider.describe()["ple_stage2_eligible"] is False
