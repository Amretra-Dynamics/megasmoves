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
    q25_7b = KNOWN_OPEN_WEIGHT_PROFILES["Qwen/Qwen2.5-7B-Instruct"]
    assert q38.ple_stage2_eligible is False
    assert q4_bf16.ple_stage2_eligible is False
    assert q4_fp8.ple_stage2_eligible is False
    assert q25_7b.ple_stage2_eligible is False
    assert q25_7b.precision == "fp16"
    assert q25_7b.tpu_v5e_8_status == "t4_dual_gpu_baseline"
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


def test_open_weight_provider_real_loopback_http_resilience() -> None:
    """Exercise real OpenAI AsyncOpenAI HTTP/SSE against an ephemeral 127.0.0.1 server."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import threading
    from megas.models.provider import parse_tool_arguments

    state = {"calls": 0, "mode": "ok"}

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _check_auth(self) -> bool:
            if self.headers.get("Authorization") != "Bearer sk-ephemeral-xyz":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"unauthorized"}}')
                return False
            return True

        def do_GET(self):
            if self.path == "/v1/models" and self._check_auth():
                body = b'{"object":"list","data":[{"id":"qwen3.8-27b","object":"model"}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        def do_POST(self):
            if not self._check_auth():
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            req = json.loads(raw.decode("utf-8"))
            state["calls"] += 1

            if state["mode"] == "reject_stream_opts" and "stream_options" in req:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"stream_options is unsupported"}}')
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if state["mode"] == "truncated":
                state["mode"] = "ok"
                self.wfile.write(b'data: {"id":"1","choices":[{"index":0,"delta":{"content":"partial"},"finish_reason":null}]}\n\n')
                return
            if state["mode"] == "bad_tool_json":
                chunks = [
                    {"id": "1", "choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {"name": "amretra_sim_run", "arguments": "{bad"}}]}, "finish_reason": None}]},
                    {"id": "1", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
                ]
            else:
                chunks = [
                    {"id": "1", "choices": [{"index": 0, "delta": {"content": "ok-loopback"}, "finish_reason": None}]},
                    {"id": "1", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 12, "completion_tokens": 3}},
                ]
            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        cfg = OpenWeightBackendConfig(
            model_id="Qwen/Qwen3.8-27B",
            base_url=f"http://127.0.0.1:{port}/v1",
            api_key="sk-ephemeral-xyz",
        )
        p = OpenWeightProvider(cfg)
        assert asyncio.run(p.health_check())["served_model_match"] is True

        # Wrong Bearer token -> HTTP 401 -> runtime_backend
        p_bad = OpenWeightProvider(OpenWeightBackendConfig("Qwen/Qwen3.8-27B", f"http://127.0.0.1:{port}/v1", "sk-wrong"))
        h_bad = asyncio.run(p_bad.health_check())
        assert h_bad["ok"] is False and h_bad["failure_class"] == "runtime_backend"

        # Adaptive 400 stream_options fallback
        state["mode"] = "reject_stream_opts"
        rep1 = asyncio.run(p.complete([{"role": "user", "content": "hi"}], []))
        assert rep1.text == "ok-loopback" and p.send_stream_options is False

        # Truncated SSE stream retried cleanly
        state["mode"] = "truncated"
        rep2 = asyncio.run(p.complete([{"role": "user", "content": "hi"}], []))
        assert rep2.text == "ok-loopback"

        # Invalid tool JSON caught by parse_tool_arguments & classified as model
        state["mode"] = "bad_tool_json"
        rep3 = asyncio.run(p.complete([{"role": "user", "content": "tool"}], []))
        parsed = parse_tool_arguments(rep3.calls[0])
        assert isinstance(parsed, str) and parsed.startswith("error: invalid JSON")
        assert classify_failure(invalid_tool_json=True) == "model"
    finally:
        srv.shutdown()
        srv.server_close()


def test_streaming_list_content_blocks_qwen35_databricks_regression() -> None:
    """Prevent TypeError when gateways stream delta.content/reasoning as typed block lists."""
    from megas.models.provider import _split_delta_content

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

    class _DumpBlock:
        def __init__(self, payload):
            self._payload = payload

        def model_dump(self):
            return self._payload

    # Direct helper checks across mixed Databricks/Qwen3.5 block shapes
    t, r = _split_delta_content(
        [
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "plan "}]},
            {"type": "thinking", "thinking": "check units"},
            {"type": "text", "text": "Vout="},
            _DumpBlock({"type": "text", "text": "6.0 V"}),
            {"type": "signature_only"},
            " (ok)",
        ],
        [{"type": "text", "text": " + trace"}],
    )
    assert t == "Vout=6.0 V (ok)"
    assert r == "plan check units + trace"

    chunks = [
        SimpleNamespace(
            usage=None,
            choices=[SimpleNamespace(delta=SimpleNamespace(
                content=[
                    {"type": "reasoning", "summary": [{"type": "summary_text", "text": "think"}]},
                    {"type": "text", "text": "159.15 Hz"},
                ],
                reasoning_content=[{"type": "text", "text": " step"}],
                reasoning=None,
                tool_calls=None,
            ), finish_reason=None)],
        ),
        SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=8, prompt_tokens_details=None),
            choices=[SimpleNamespace(delta=SimpleNamespace(
                content=[" done"],
                reasoning_content=None,
                reasoning=None,
                tool_calls=None,
            ), finish_reason="stop")],
        ),
    ]

    class _FakeCompletions:
        async def create(self, **kwargs):
            return _FakeStream(chunks)

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()), models=None)
    cfg = OpenWeightBackendConfig(
        model_id="system.ai.qwen35-122b-a10b",
        served_model_name="system.ai.qwen35-122b-a10b",
        base_url="https://dbc-example.cloud.databricks.com/ai-gateway/mlflow/v1",
        api_key="sk-test-token",
        allow_remote=True,
    )
    prov = OpenWeightProvider(cfg, client=fake_client)
    rep = asyncio.run(prov.complete([{"role": "user", "content": "cutoff?"}], []))
    assert rep.text == "159.15 Hz done"
    assert rep.reasoning == "think step"
    assert rep.prompt_tokens == 20 and rep.completion_tokens == 8

