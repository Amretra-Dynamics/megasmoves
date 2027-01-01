# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Offline transport-contract tests. No CLI subprocess, HTTP or external service."""

from __future__ import annotations

import json

import pytest

from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.models.provider import ModelProvider, ModelReply, StreamCutError
from megas.runtime.engine import MegasPhysicalRuntime
import megas.tools.registry as registry


def make_run(root, monkeypatch, api="openai-compatible/amretra-agent", name="amretra-agent", **kwargs):
    monkeypatch.setenv("MODEL_API", api)
    monkeypatch.setenv("MODEL_NAME", name)
    monkeypatch.delenv("MEGAS_MAX_REPLIES", raising=False)
    provider = ModelProvider(client=object(), api_key="offline", base_url="http://localhost.invalid")
    provider.retry_gate.minimum = 0.0001
    return MegasPhysicalRuntime(LocalWorkspaceAdapter(root, timeout_sec=3600), provider, **kwargs)


@pytest.mark.parametrize("api,name,expected", [
    ("openai-compatible/amretra-agent", "amretra-agent", 60),
    ("google-cloud/gemini-helium", "gemini-helium", None),
    ("openai-compatible/other", "amretra-agent", None),
    ("openai-compatible/amretra-agent", "other", None),
    ("", "amretra-agent", None),
])
def test_kit_model_pair_is_an_explicit_opt_in(tmp_path, monkeypatch, api, name, expected):
    run = make_run(tmp_path, monkeypatch, api, name)
    assert run.max_replies == expected


@pytest.mark.parametrize("override,expected", [(7, 7), (120, 60)])
def test_bridge_only_permits_lower_overrides(tmp_path, monkeypatch, override, expected):
    run = make_run(tmp_path, monkeypatch, max_replies=override)
    assert run.max_replies == expected


@pytest.mark.asyncio
async def test_transport_retries_count_against_actual_role_budget(tmp_path, monkeypatch):
    run = make_run(tmp_path, monkeypatch)
    attempts = []

    async def stream(messages, tools, *, tool_choice, timeout):
        attempts.append(tool_choice)
        if len(attempts) % 2:
            raise StreamCutError("synthetic retry")
        return ModelReply(text="ok", finish="stop")

    run.provider._stream_once = stream
    await run.solve("Summarize the supplied assumptions")
    print("retry accounting", len(attempts), "attempts", run.replies_used, "charged")
    assert len(attempts) == run.replies_used == 16


@pytest.mark.asyncio
async def test_retries_stop_before_crossing_one_request_boundary(tmp_path, monkeypatch):
    run = make_run(tmp_path, monkeypatch, max_replies=1)
    attempts = []

    async def stream(messages, tools, **kwargs):
        attempts.append(kwargs["tool_choice"])
        if len(attempts) == 1:
            raise StreamCutError("synthetic retry")
        return ModelReply(text="late", finish="stop")

    run.provider._stream_once = stream
    await run.solve("Check assumptions")
    assert len(attempts) == run.replies_used == 1


@pytest.mark.asyncio
async def test_busy_bridge_finishes_within_budget_even_with_retries(tmp_path, monkeypatch):
    run = make_run(tmp_path, monkeypatch)
    attempts = []
    wraps = []

    async def stream(messages, tools, *, tool_choice, timeout):
        attempts.append(tool_choice)
        assert len(attempts) <= 65
        if len(attempts) % 4 == 0:
            raise StreamCutError("synthetic retry")
        if tool_choice == "none":
            wraps.append(len(attempts))
            return ModelReply(text="PASS", finish="stop")
        return ModelReply(calls={0: {
            "name": "context_query", "id": str(len(attempts)),
            "arguments": json.dumps({"query": f"reading{len(attempts)}"}),
            "extra": {}, "function_extra": {},
        }}, finish="tool_calls")

    run.provider._stream_once = stream
    await run.solve("Check dimensions and units")
    print("busy bridge", len(attempts), "attempts", run.replies_used, "charged", "wraps", wraps)
    assert len(attempts) == run.replies_used <= 60
    assert wraps and wraps[0] <= 6


@pytest.mark.asyncio
async def test_inline_transport_uses_searchable_mcp_fallback_without_losing_validation(tmp_path, monkeypatch):
    class Client:
        def __init__(self, adapter, spec):
            self.name = "survey"

        async def initialize(self):
            pass

        async def list_tools(self):
            return [{"name": "measure", "inputSchema": {
                "type": "object", "required": ["level"],
                "$defs": {"field": {"type": "number"}}, "properties": {"level": {"$ref": "#/$defs/field"}},
            }}]

        async def call_tool_text(self, name, payload):
            assert payload == {"level": 2}
            return "readback"

    monkeypatch.setattr(registry, "StreamableMCPClient", Client)
    run = make_run(tmp_path, monkeypatch)
    run.adapter.mcp_servers = [{}]
    await run.tools.discover_mcp()
    names = [item["function"]["name"] for item in run.tools.tool_defs]
    assert "mcp_call" in names and "survey__measure" not in names
    assert "$ref" not in json.dumps(run.tools.tool_defs)
    args = {"tool": "survey__measure", "arguments": {"level": 2}}
    assert await run.tools.execute("mcp_call", args) == "readback"
    args["arguments"] = {"level": "malformed"}
    assert (await run.tools.execute("mcp_call", args)).startswith("error:")
