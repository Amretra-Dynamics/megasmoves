# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Streamable HTTP MCP client over PLE's authorized `http` protocol request."""

from __future__ import annotations

import itertools
import json
import re
from typing import Any

from megas.adapters.base import EnvironmentAdapter


class MCPError(RuntimeError):
    """Raised on HTTP, JSON-RPC, or truncation failure from a task MCP server."""


class StreamableMCPClient:
    """Calls task-local MCP servers using JSON-RPC POST over `adapter.http`."""

    DEFAULT_VERSION = "2025-06-18"

    def __init__(self, adapter: EnvironmentAdapter, spec: dict[str, Any], *, timeout_sec: int = 300):
        self.adapter = adapter
        self.name = str(spec.get("name") or "mcp")
        self.url = str(spec.get("url") or "")
        self.timeout_sec = timeout_sec
        self.headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self._ids = itertools.count(1)
        self.tools: list[dict[str, Any]] = []

    @staticmethod
    def parse_messages(body: str) -> list[dict[str, Any]]:
        text = body.strip()
        if not text:
            return []
        if text.startswith(("{", "[")):
            chunks = [text]
        else:
            chunks = [
                "\n".join(
                    line[5:].lstrip()
                    for line in block.splitlines()
                    if line.startswith("data:")
                )
                for block in re.split(r"\r?\n\r?\n", text)
            ]
        found: list[dict[str, Any]] = []
        for chunk in chunks:
            if not chunk.strip():
                continue
            try:
                parsed = json.loads(chunk)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                found.append(parsed)
            elif isinstance(parsed, list):
                found.extend(item for item in parsed if isinstance(item, dict))
        return found

    async def rpc(self, method: str, params: dict[str, Any] | None = None, *, notify: bool = False) -> dict[str, Any] | None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = next(self._ids)
        reply = await self.adapter.http(
            self.url,
            method="POST",
            headers=dict(self.headers),
            body=json.dumps(msg).encode("utf-8"),
            timeout_sec=self.timeout_sec,
        )
        if reply.get("truncated"):
            raise MCPError(f"{self.name}.{method}: response exceeded protocol 10 MB limit")
        for key, value in (reply.get("headers") or {}).items():
            if key.lower() == "mcp-session-id":
                self.headers["Mcp-Session-Id"] = value
        if notify:
            return None
        body_text = (reply.get("body") or b"").decode("utf-8", errors="replace")
        if int(reply.get("status", 500)) >= 400:
            raise MCPError(f"{self.name}.{method}: HTTP {reply.get('status')}: {body_text[:300]!r}")
        for answer in self.parse_messages(body_text):
            if answer.get("id") == msg["id"]:
                if "error" in answer:
                    raise MCPError(f"{self.name}.{method}: {answer['error']}")
                res = answer.get("result")
                return res if isinstance(res, dict) else {}
        raise MCPError(f"{self.name}.{method}: no matching JSON-RPC answer in {body_text[:300]!r}")

    async def initialize(self) -> dict[str, Any]:
        result = await self.rpc(
            "initialize",
            {
                "protocolVersion": self.DEFAULT_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "megas-moves-physical", "version": "0.1.0"},
            },
        )
        assert result is not None
        ver = result.get("protocolVersion")
        self.headers["MCP-Protocol-Version"] = ver if isinstance(ver, str) and ver else self.DEFAULT_VERSION
        await self.rpc("notifications/initialized", notify=True)
        return result

    async def list_tools(self, *, max_pages: int = 64, max_tools: int = 4096) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _ in range(max_pages):
            page = await self.rpc("tools/list", {"cursor": cursor} if cursor else {})
            assert page is not None
            raw = page.get("tools") if isinstance(page.get("tools"), list) else []
            if len(tools) + len(raw) > max_tools:
                raise MCPError(f"{self.name}.tools/list: catalog exceeds {max_tools} tool limit")
            for item in raw:
                if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]:
                    tools.append({
                        **item,
                        "description": str(item.get("description") or ""),
                        "inputSchema": item["inputSchema"] if isinstance(item.get("inputSchema"), dict) else {"type": "object", "properties": {}},
                    })
            cursor = page.get("nextCursor")
            if cursor is None:
                break
            # Cursor cycle & length guard aligned with `megasmoves/worker/megas/mcp/protocol.py:_listed`.
            if not isinstance(cursor, str) or not cursor or len(cursor) > 2048 or cursor in seen_cursors:
                raise MCPError(f"{self.name}.tools/list: invalid or cyclic pagination cursor")
            seen_cursors.add(cursor)
        self.tools = tools
        return tools

    async def call_tool_text(self, tool_name: str, arguments: dict[str, Any]) -> str:
        result = await self.rpc("tools/call", {"name": tool_name, "arguments": arguments})
        assert result is not None
        parts: list[str] = []
        content = result.get("content") if isinstance(result.get("content"), list) else []
        for item in content:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind == "text":
                parts.append(str(item.get("text", "")))
            elif kind == "resource":
                parts.append(json.dumps(item.get("resource"))[:30_000])
            elif kind == "resource_link":
                parts.append(json.dumps(item)[:30_000])
            else:
                parts.append(f"[{kind or 'unknown'} content omitted]")
        if not parts and result.get("structuredContent") is not None:
            parts.append(json.dumps(result["structuredContent"]))
        text = "\n".join(parts) or "(no content)"
        return f"error: {text}" if result.get("isError") else text
