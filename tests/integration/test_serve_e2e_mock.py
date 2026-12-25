from __future__ import annotations

import asyncio
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from typing import Any

import pytest
from websockets.asyncio.client import connect as ws_connect

PLE_ROOT = Path("/home/devone/.gemini/antigravity/scratch/ple-audit/ple")
if PLE_ROOT.exists() and str(PLE_ROOT) not in sys.path:
    sys.path.insert(0, str(PLE_ROOT))
from kit import protocol as ple_proto  # type: ignore[import-not-found]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _sse_tool_call(call_id: str, name: str, args: dict[str, Any]) -> bytes:
    chunk1 = {"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}, "finish_reason": None}]}
    chunk2 = {"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 50, "completion_tokens": 15}}
    return f"data: {json.dumps(chunk1)}\n\ndata: {json.dumps(chunk2)}\n\ndata: [DONE]\n\n".encode()


def _sse_text(text: str) -> bytes:
    chunk1 = {"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]}
    chunk2 = {"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 60, "completion_tokens": 5}}
    return f"data: {json.dumps(chunk1)}\n\ndata: {json.dumps(chunk2)}\n\ndata: [DONE]\n\n".encode()


@pytest.mark.asyncio
async def test_serve_subprocess_e2e_smoke_and_mcp_over_real_http_sse() -> None:
    """Mimics `kit check` smoke + MCP stages without Docker using a mock SSE LLM endpoint."""
    llm_port = _free_port()
    ws_port = _free_port()
    state = {"turn": 0}

    class MockLLM(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            assert req["model"] == "gemini-helium"
            state["turn"] += 1
            if state["turn"] == 1:
                body = _sse_tool_call("tc1", "apps__secret_word", {})
            elif state["turn"] == 2:
                last_tool = next(m["content"] for m in reversed(req["messages"]) if m.get("role") == "tool")
                assert "MCP-E2E-77" in last_tool
                body = _sse_tool_call("tc2", "write_file", {"path": "/app/mcp.txt", "content": "MCP-E2E-77"})
            else:
                body = _sse_text("done")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: Any) -> None:
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", llm_port), MockLLM)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    repo = Path(__file__).resolve().parents[2]
    env = {
        **os.environ,
        "PORT": str(ws_port),
        "MODEL_API": "google-cloud/gemini-helium",
        "MODEL_NAME": "gemini-helium",
        "MODEL_BASE_URL": f"http://127.0.0.1:{llm_port}/v1",
        "OPENAI_BASE_URL": f"http://127.0.0.1:{llm_port}/v1",
        "MODEL_API_KEY": "local-test-only",
        "OPENAI_API_KEY": "local-test-only",
        "PHYSICAL_EXECUTION_ENABLED": "false",
    }
    proc = subprocess.Popen([sys.executable, str(repo / "serve.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    files: dict[str, bytes] = {}
    usage_frames = 0
    done_msg: dict[str, Any] = {}
    try:
        ws = None
        t0 = time.monotonic()
        while time.monotonic() - t0 < 10.0:
            try:
                ws = await ws_connect(f"ws://127.0.0.1:{ws_port}", max_size=16 << 20)
                break
            except OSError:
                await asyncio.sleep(0.1)
        assert ws is not None, "serve.py failed to start"
        async with ws:
            mcp_servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/", "transport": "streamable-http"}]
            task = ple_proto.task_message(
                session="e2e_mcp_smoke",
                instruction="Call secret_word on apps and write /app/mcp.txt.",
                workdir="/app",
                agent_timeout_sec=300,  # exercises fast-path smoke mode like kit check
                mcp_servers=mcp_servers,
            )
            await ws.send(json.dumps(task))
            async for raw in ws:
                msg = ple_proto.parse_frame(raw)
                if msg["type"] in ple_proto.REQUESTS:
                    norm = ple_proto.check_request(msg)
                    if norm["type"] == "http":
                        rpc = json.loads(norm["body"].decode())
                        if rpc["method"] == "initialize":
                            data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}}
                            body = b"event: message\ndata: " + json.dumps(data).encode() + b"\n\n"
                            await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "status": 200, "headers": {"Content-Type": "text/event-stream", "Mcp-Session-Id": "s1"}, "body_b64": base64.b64encode(body).decode(), "truncated": False}))
                        elif rpc["method"] == "notifications/initialized":
                            await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "status": 202, "headers": {}, "body_b64": "", "truncated": False}))
                        elif rpc["method"] == "tools/list":
                            data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"tools": [{"name": "secret_word", "description": "Return secret", "inputSchema": {"type": "object"}}]}}
                            body = b"event: message\ndata: " + json.dumps(data).encode() + b"\n\n"
                            await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "status": 200, "headers": {"Content-Type": "text/event-stream"}, "body_b64": base64.b64encode(body).decode(), "truncated": False}))
                        else:
                            data = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"content": [{"type": "text", "text": "MCP-E2E-77"}], "isError": False}}
                            body = b"event: message\ndata: " + json.dumps(data).encode() + b"\n\n"
                            await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "status": 200, "headers": {"Content-Type": "text/event-stream"}, "body_b64": base64.b64encode(body).decode(), "truncated": False}))
                    elif norm["type"] == "write_file":
                        files[norm["path"]] = norm["content"]
                        await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "size": len(norm["content"])}))
                    elif norm["type"] == "read_file":
                        if norm["path"] in files:
                            await ws.send(json.dumps({"type": "result", "id": norm["id"], "ok": True, "content_b64": base64.b64encode(files[norm["path"]]).decode(), "size": len(files[norm["path"]]), "truncated": False}))
                        else:
                            await ws.send(json.dumps(ple_proto.error_result(norm["id"], "not found")))
                elif msg["type"] == "usage":
                    ple_proto.check_usage(msg)
                    usage_frames += 1
                elif msg["type"] == "done":
                    done_msg = msg
                    break
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        srv.shutdown()

    assert files["/app/mcp.txt"] == b"MCP-E2E-77"
    assert done_msg["final_message"] == "done"
    assert usage_frames == 3
