from __future__ import annotations

import asyncio
import base64
import json
import socket
import sys
from pathlib import Path
from typing import Any

import pytest
import websockets
from websockets.asyncio.client import connect as ws_connect
from websockets.asyncio.server import serve as ws_serve

# Load exact upstream google-research/ple protocol validator if available.
PLE_ROOT = Path("/home/devone/.gemini/antigravity/scratch/ple-audit/ple")
if PLE_ROOT.exists() and str(PLE_ROOT) not in sys.path:
    sys.path.insert(0, str(PLE_ROOT))
from kit import protocol as ple_proto  # type: ignore[import-not-found]

from megas.adapters.ple.mcp import StreamableMCPClient
from megas.adapters.ple.protocol import PLEProtocolError, SessionCancelled
from megas.adapters.ple.server import PLESessionAdapter, handle_ws_connection


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_ple_protocol_exec_rw_chunked_mcp_concurrency_and_duplicates() -> None:
    port = _free_port()
    mcp_servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/", "transport": "streamable-http"}]
    written_chunks: dict[str, bytearray] = {}
    validated_frames = 0
    max_observed_in_flight = 0
    cur_in_flight = 0
    received_usage: list[dict[str, Any]] = []
    done_frame: dict[str, Any] = {}

    async def handler(session: PLESessionAdapter) -> str:
        # 1. exec
        r = await session.exec("echo hi", timeout_sec=30)
        assert r.exit_code == 0 and r.output == "hi\n"
        # 2. write_file > 10 MB (chunked via append)
        big = b"A" * (10_500_000)
        sz = await session.write_file("/app/big.bin", big)
        assert sz == len(big)
        # 3. read_file missing -> ok: false -> PLEProtocolError
        with pytest.raises(PLEProtocolError):
            await session.read_file("/app/missing.txt")
        # 4. 16 concurrent execs must be bounded by MAX_IN_FLIGHT = 8
        res_all = await asyncio.gather(*(session.exec(f"echo {i}") for i in range(16)))
        assert len(res_all) == 16
        # 5. MCP Streamable HTTP (SSE + pagination + session id + header)
        mcp = StreamableMCPClient(session, session.mcp_servers[0])
        await mcp.initialize()
        tools = await mcp.list_tools()
        assert [t["name"] for t in tools] == ["secret_word", "page2_tool"]
        assert await mcp.call_tool_text("secret_word", {}) == "MCP-VERIFIED"
        # 6. Disallowed URL traversal rejected client-side before sending
        with pytest.raises(PLEProtocolError):
            await session.http("http://127.0.0.1:8000/mcp/../admin")
        # 7. Usage frame
        await session.usage("gemini-helium", 1200, 300, 400)
        await session.log("protocol suite complete")
        return "all protocol checks passed"

    async def on_conn(ws: Any) -> None:
        await handle_ws_connection(ws, handler)

    async with ws_serve(on_conn, "127.0.0.1", port, max_size=16 << 20, ping_interval=None):
        async with ws_connect(f"ws://127.0.0.1:{port}", max_size=16 << 20) as ws:
            task_msg = ple_proto.task_message(
                session="test_proto_1",
                instruction="Verify PLE protocol",
                workdir="/app",
                agent_timeout_sec=120,
                mcp_servers=mcp_servers,
            )
            await ws.send(json.dumps(task_msg))

            async def answer_request(msg: dict[str, Any]) -> None:
                nonlocal cur_in_flight, max_observed_in_flight
                norm = ple_proto.check_request(msg)
                cur_in_flight += 1
                max_observed_in_flight = max(max_observed_in_flight, cur_in_flight)
                try:
                    if norm["type"] == "exec":
                        if "echo " in norm["command"] and norm["command"] != "echo hi":
                            await asyncio.sleep(0.03)
                        out = norm["command"].replace("echo ", "") + "\n"
                        reply = {"type": "result", "id": norm["id"], "exit_code": 0, "output": out, "truncated": False, "timed_out": False}
                    elif norm["type"] == "write_file":
                        buf = written_chunks.setdefault(norm["path"], bytearray())
                        if not norm["append"]:
                            buf.clear()
                        buf.extend(norm["content"])
                        reply = {"type": "result", "id": norm["id"], "ok": True, "size": len(buf)}
                    elif norm["type"] == "read_file":
                        reply = ple_proto.error_result(norm["id"], "file not found")
                    elif norm["type"] == "http":
                        assert ple_proto.mcp_allows(norm["url"], mcp_servers)
                        rpc = json.loads(norm["body"].decode())
                        method = rpc["method"]
                        if method == "initialize":
                            data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}}
                        elif method == "notifications/initialized":
                            reply = {"type": "result", "id": norm["id"], "ok": True, "status": 202, "headers": {}, "body_b64": "", "truncated": False}
                            await ws.send(json.dumps(reply))
                            return
                        elif method == "tools/list":
                            if not (rpc.get("params") or {}).get("cursor"):
                                data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"tools": [{"name": "secret_word", "description": "s", "inputSchema": {"type": "object"}}], "nextCursor": "p2"}}
                            else:
                                data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"tools": [{"name": "page2_tool", "description": "p2", "inputSchema": {"type": "object"}}]}}
                        else:
                            data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"content": [{"type": "text", "text": "MCP-VERIFIED"}], "isError": False}}
                        sse = b"event: message\ndata: " + json.dumps(data).encode() + b"\n\n"
                        reply = {"type": "result", "id": norm["id"], "ok": True, "status": 200, "headers": {"Content-Type": "text/event-stream", "Mcp-Session-Id": "sess-1"}, "body_b64": base64.b64encode(sse).decode(), "truncated": False}
                    await ws.send(json.dumps(reply))
                    # Inject duplicate result frame AND malformed non-JSON frame to verify resilience!
                    if norm["type"] == "exec" and norm["command"] == "echo hi":
                        await ws.send(json.dumps(reply))
                        await ws.send("not-json-noise")
                finally:
                    cur_in_flight -= 1

            pending: list[asyncio.Task[None]] = []
            async for raw in ws:
                msg = ple_proto.parse_frame(raw)
                validated_frames += 1
                if msg["type"] in ple_proto.REQUESTS:
                    pending.append(asyncio.create_task(answer_request(msg)))
                elif msg["type"] == "usage":
                    received_usage.append(ple_proto.check_usage(msg))
                elif msg["type"] == "done":
                    done_frame = msg
                    break
            if pending:
                await asyncio.gather(*pending)

    assert done_frame["final_message"] == "all protocol checks passed"
    assert len(written_chunks["/app/big.bin"]) == 10_500_000
    assert max_observed_in_flight <= 8
    assert len(received_usage) == 1 and received_usage[0]["input_tokens"] == 1200
    assert validated_frames > 15


@pytest.mark.asyncio
async def test_ple_cancel_emits_done_within_grace() -> None:
    port = _free_port()

    async def slow_handler(session: PLESessionAdapter) -> str:
        session.final_message = "partial engineering summary"
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            raise
        return "finished"

    async def on_conn(ws: Any) -> None:
        await handle_ws_connection(ws, slow_handler)

    async with ws_serve(on_conn, "127.0.0.1", port, max_size=16 << 20, ping_interval=None):
        async with ws_connect(f"ws://127.0.0.1:{port}", max_size=16 << 20) as ws:
            await ws.send(json.dumps(ple_proto.task_message(session="cancel_1", instruction="long task", workdir="/app", agent_timeout_sec=60, mcp_servers=[])))
            await asyncio.sleep(0.1)
            await ws.send(json.dumps({"type": "cancel", "reason": "timeout"}))
            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            reply = ple_proto.parse_frame(raw)
            assert reply["type"] == "done"
            assert reply["final_message"] == "partial engineering summary"
