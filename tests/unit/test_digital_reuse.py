# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Tests verifying Architectural Correction: verbatim reuse, cursor guard, and digital bridge."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from megas.adapters.digital_tools import (
    DigitalBridgeDisabledInPLEError,
    DigitalCapabilityBridge,
)
from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.adapters.ple.mcp import MCPError, StreamableMCPClient
from megas.adapters.ple.protocol import MAX_READ_BYTES
from megas.context.fabric import EngineeringContextStore
from megas.planning.task_graph import EngineeringTaskGraph
from megas.tools.registry import ToolRegistry
from megas.vendor.bounded_io import read_bounded_bytes
from megas.vendor.mcp_validation import validate_tool_arguments
from megas.verification.engine import VerificationReport
from matterpkg.resolver.resolver import EngineeringResolver


def test_vendored_digital_utilities_match_upstream_sha256() -> None:
    repo = Path(__file__).resolve().parents[2]
    lock = json.loads((repo / "UPSTREAM_LOCK.json").read_text(encoding="utf-8"))
    entries = [
        e for e in lock["upstreams"]["Amretra-Dynamics/megasmoves"]["adapted_files"]
        if e.get("vendored_exact")
    ]
    assert {e["target"] for e in entries} == {
        "megas/vendor/mcp_validation.py",
        "megas/vendor/bounded_io.py",
    }
    for e in entries:
        digest = hashlib.sha256((repo / e["target"]).read_bytes()).hexdigest()
        assert digest == e["sha256"], f"Vendored file drifted: {e['target']}"


def test_reused_mcp_validation_blocks_external_ref_and_bad_args() -> None:
    with pytest.raises(ValueError, match="external schema reference"):
        validate_tool_arguments("evil", {"$ref": "https://attacker.example/schema.json"}, {})
    with pytest.raises(ValueError, match="failed schema validation"):
        validate_tool_arguments(
            "calc",
            {"type": "object", "properties": {"x": {"type": "number"}}, "required": ["x"]},
            {"x": "not_a_number"},
        )


@pytest.mark.asyncio
async def test_local_workspace_uses_bounded_io_limit(tmp_path: Path) -> None:
    f = tmp_path / "small.txt"
    f.write_text("ok", encoding="utf-8")
    assert read_bounded_bytes(f, max_bytes=16) == b"ok"
    adapter = LocalWorkspaceAdapter(tmp_path)
    assert await adapter.read_file("small.txt") == b"ok"

    big = tmp_path / "too_big.bin"
    with big.open("wb") as fh:
        fh.seek(MAX_READ_BYTES)
        fh.write(b"x")
    with pytest.raises(ValueError, match="safety limit"):
        await adapter.read_file("too_big.bin")


@pytest.mark.asyncio
async def test_mcp_cursor_cycle_guard_and_registry_validation(tmp_path: Path) -> None:
    class _CyclicAdapter:
        workdir = "/app"
        mcp_servers: list[dict[str, Any]] = []

        async def http(self, url: str, body: bytes = b"", **_kwargs: Any) -> dict[str, Any]:
            req_id = json.loads(body.decode("utf-8"))["id"]
            resp = json.dumps({"jsonrpc": "2.0", "id": req_id, "result": {"tools": [], "nextCursor": "loop"}}).encode()
            return {"status": 200, "headers": {}, "body": resp, "truncated": False}

    client = StreamableMCPClient(_CyclicAdapter(), {"name": "cyc", "url": "http://127.0.0.1:9/mcp"})  # type: ignore[arg-type]
    with pytest.raises(MCPError, match="cyclic pagination cursor"):
        await client.list_tools()

    # Registry enforces reused validate_tool_arguments before calling MCP server
    called = False

    class _FakeMCP:
        name = "sim"

        async def call_tool_text(self, tool_name: str, args: dict[str, Any]) -> str:
            nonlocal called
            called = True
            return "ran"

    adapter = LocalWorkspaceAdapter(tmp_path)
    reg = ToolRegistry(
        adapter,
        EngineeringResolver(environment="local_workspace"),
        EngineeringContextStore("m_val"),
        EngineeringTaskGraph(mission_id="m_val"),
        VerificationReport("m_val"),
    )
    reg.mcp_tools["sim__area"] = (
        _FakeMCP(),  # type: ignore[assignment]
        {"name": "area", "inputSchema": {"type": "object", "properties": {"w": {"type": "number"}}, "required": ["w"]}},
    )
    bad = await reg.execute("sim__area", {"w": "oops"})
    assert "failed schema validation" in bad and called is False
    good = await reg.execute("sim__area", {"w": 4.0})
    assert good == "ran" and called is True


@pytest.mark.asyncio
async def test_digital_capability_bridge_isolated_from_ple() -> None:
    async def _list() -> list[dict[str, Any]]:
        return [
            {
                "name": "linux_ui_observe",
                "description": "Observe desktop UI",
                "inputSchema": {"type": "object", "properties": {"window": {"type": "string"}}, "required": ["window"]},
            },
            {"name": "unrelated_tool", "description": "Ignored", "inputSchema": {"type": "object"}},
        ]

    invoked: list[tuple[str, dict[str, Any]]] = []

    async def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
        invoked.append((name, args))
        return {"ok": True}

    ple_bridge = DigitalCapabilityBridge(environment="ple", list_tools_fn=_list, call_tool_fn=_call)
    with pytest.raises(DigitalBridgeDisabledInPLEError):
        await ple_bridge.discover()
    with pytest.raises(DigitalBridgeDisabledInPLEError):
        await ple_bridge.invoke("linux_ui_observe", {"window": "FreeCAD"})

    local_bridge = DigitalCapabilityBridge(environment="local_workspace", list_tools_fn=_list, call_tool_fn=_call)
    found = await local_bridge.discover()
    assert [t.name for t in found] == ["linux_ui_observe"]
    with pytest.raises(ValueError, match="failed schema validation"):
        await local_bridge.invoke("linux_ui_observe", {})
    assert await local_bridge.invoke("linux_ui_observe", {"window": "FreeCAD"}) == {"ok": True}
    assert invoked == [("linux_ui_observe", {"window": "FreeCAD"})]
