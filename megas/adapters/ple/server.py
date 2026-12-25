# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Official PLE v1 WebSocket server and EnvironmentAdapter implementation."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import itertools
import json
import os
import sys
import time
from typing import Any, Awaitable, Callable

from websockets.asyncio.server import serve as _ws_serve
from websockets.exceptions import ConnectionClosed

from megas.adapters.base import EnvironmentAdapter, ExecResult
from megas.adapters.ple.protocol import (
    HTTP_METHODS,
    MAX_FRAME_BYTES,
    MAX_HTTP_BYTES,
    MAX_IN_FLIGHT,
    MAX_LOG_CHARS,
    MAX_TIMEOUT_SEC,
    PLEProtocolError,
    SessionCancelled,
    WRITE_CHUNK_BYTES,
    clamp_timeout,
    mcp_allows,
    positive_int,
    serialize_frame,
    truncate_final,
    validate_text,
)


class PLESessionAdapter(EnvironmentAdapter):
    """EnvironmentAdapter communicating strictly over the PLE WebSocket protocol."""

    def __init__(self, ws: Any, task: dict[str, Any]):
        self.name = "ple"
        self.ws = ws
        self.task = task
        self.session_id = str(task.get("session") or "")
        self.instruction = str(task["instruction"])
        self.workdir = str(task.get("workdir") or "/app")
        limits = task.get("limits")
        self.limits: dict[str, Any] = limits if isinstance(limits, dict) else {}
        servers = task.get("mcp_servers")
        self.mcp_servers: list[dict[str, Any]] = (
            [s for s in servers if isinstance(s, dict)] if isinstance(servers, list) else []
        )
        budget = self.limits.get("agent_timeout_sec")
        self._deadline = (
            time.monotonic() + float(budget)
            if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0
            else None
        )
        self.final_message = ""
        self.cancelled = asyncio.Event()
        self.cancel_reason = ""
        self._ids = itertools.count(1)
        self._waiting: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._send_lock = asyncio.Lock()
        self._in_flight = asyncio.Semaphore(MAX_IN_FLIGHT)
        self.duplicate_results_ignored = 0
        self.malformed_incoming_skipped = 0

    def time_left(self) -> float | None:
        return None if self._deadline is None else self._deadline - time.monotonic()

    async def send_frame(self, message: dict[str, Any]) -> None:
        raw = serialize_frame(message)
        async with self._send_lock:
            await self.ws.send(raw)

    async def _reader_loop(self) -> None:
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    self.malformed_incoming_skipped += 1
                    print(f"ple-adapter: skipped non-JSON frame", file=sys.stderr, flush=True)
                    continue
                if not isinstance(msg, dict):
                    self.malformed_incoming_skipped += 1
                    continue
                mtype = msg.get("type")
                if mtype == "result":
                    rid = msg.get("id")
                    if isinstance(rid, str) and rid in self._waiting:
                        fut = self._waiting.pop(rid)
                        if not fut.done():
                            fut.set_result(msg)
                    else:
                        # Duplicate or late result for an already-completed/unknown ID
                        self.duplicate_results_ignored += 1
                elif mtype == "cancel":
                    self.cancel_reason = str(msg.get("reason") or "cancelled")
                    break
        except ConnectionClosed:
            self.cancel_reason = self.cancel_reason or "connection_closed"
        except Exception as exc:  # noqa: BLE001
            self.cancel_reason = f"reader_error:{type(exc).__name__}"
            print(f"ple-adapter reader stopped: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        finally:
            self.cancelled.set()
            for fut in list(self._waiting.values()):
                if not fut.done():
                    fut.set_exception(SessionCancelled(self.cancel_reason or "cancelled"))
            self._waiting.clear()

    async def _request(self, kind: str, **fields: Any) -> dict[str, Any]:
        if self.cancelled.is_set():
            raise SessionCancelled(self.cancel_reason or "cancelled")
        async with self._in_flight:
            if self.cancelled.is_set():
                raise SessionCancelled(self.cancel_reason or "cancelled")
            rid = str(next(self._ids))
            payload = {"type": kind, "id": rid, **{k: v for k, v in fields.items() if v is not None}}
            frame = serialize_frame(payload)
            fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
            self._waiting[rid] = fut
            try:
                try:
                    async with self._send_lock:
                        await self.ws.send(frame)
                except ConnectionClosed:
                    self.cancelled.set()
                    if fut.done() and not fut.cancelled():
                        fut.exception()
                    raise SessionCancelled("connection_closed") from None
                return await fut
            finally:
                self._waiting.pop(rid, None)

    async def exec(self, command: str, timeout_sec: int = 120) -> ExecResult:
        cmd = validate_text("exec.command", command)
        cap = int(self.limits.get("exec_timeout_sec") or MAX_TIMEOUT_SEC)
        timeout = clamp_timeout(timeout_sec, default=120, cap=min(cap, MAX_TIMEOUT_SEC))
        res = await self._request("exec", command=cmd, timeout_sec=timeout)
        if not res.get("ok", True):
            raise PLEProtocolError(str(res.get("error") or "exec failed"))
        return ExecResult(
            exit_code=int(res.get("exit_code", 0)),
            output=str(res.get("output") or ""),
            truncated=bool(res.get("truncated")),
            timed_out=bool(res.get("timed_out")),
        )

    async def read_file(self, path: str) -> bytes:
        norm = validate_text("read_file.path", path)
        res = await self._request("read_file", path=norm)
        if not res.get("ok"):
            raise PLEProtocolError(str(res.get("error") or f"read_file failed for {path}"))
        if res.get("truncated"):
            raise PLEProtocolError(
                f"{path} is {res.get('size')} bytes (> 10 MB single-read cap); read it in chunks via exec"
            )
        return base64.b64decode(res.get("content_b64") or "")

    async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
        norm = validate_text("write_file.path", path)
        if not isinstance(data, (bytes, bytearray, str)):
            raise PLEProtocolError("write_file data must be bytes or str")
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        size = 0
        for start in range(0, max(len(raw), 1), WRITE_CHUNK_BYTES):
            chunk = raw[start : start + WRITE_CHUNK_BYTES]
            res = await self._request(
                "write_file",
                path=norm,
                content_b64=base64.b64encode(chunk).decode("ascii"),
                append=bool(append) or (start > 0),
            )
            if not res.get("ok"):
                raise PLEProtocolError(str(res.get("error") or f"write_file failed for {path}"))
            size = int(res.get("size", size))
        return size

    async def http(
        self,
        url: str,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        clean_url = validate_text("http.url", url)
        if not mcp_allows(clean_url, self.mcp_servers):
            raise PLEProtocolError(f"http url {clean_url!r} is not under any authorized task MCP server")
        verb = str(method or "GET").upper()
        if verb not in HTTP_METHODS:
            raise PLEProtocolError(f"Unsupported HTTP method: {verb!r}")
        hdrs = headers or {}
        if not isinstance(hdrs, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in hdrs.items()):
            raise PLEProtocolError("http.headers must map strings to strings")
        for k, v in hdrs.items():
            validate_text("http.header", f"{k}:{v}")
        if not isinstance(body, (bytes, bytearray)):
            raise PLEProtocolError("http.body must be bytes")
        if len(body) > MAX_HTTP_BYTES:
            raise PLEProtocolError(f"http.body exceeds {MAX_HTTP_BYTES} bytes")
        res = await self._request(
            "http",
            url=clean_url,
            method=verb,
            headers=hdrs,
            body_b64=base64.b64encode(bytes(body)).decode("ascii"),
            timeout_sec=clamp_timeout(timeout_sec, default=120, cap=MAX_TIMEOUT_SEC),
        )
        if not res.get("ok", True):
            raise PLEProtocolError(str(res.get("error") or "http request failed"))
        return {
            "status": int(res.get("status", 500)),
            "headers": dict(res.get("headers") or {}),
            "body": base64.b64decode(res.get("body_b64") or ""),
            "truncated": bool(res.get("truncated")),
        }

    async def log(self, text: str) -> None:
        with contextlib.suppress(ConnectionClosed, PLEProtocolError):
            await self.send_frame({"type": "log", "text": str(text)[:MAX_LOG_CHARS]})

    async def usage(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> None:
        with contextlib.suppress(ConnectionClosed, PLEProtocolError):
            await self.send_frame({
                "type": "usage",
                "model": str(model or "")[:200],
                "input_tokens": positive_int(input_tokens, 0),
                "output_tokens": positive_int(output_tokens, 0),
                "cache_read_tokens": positive_int(cache_read_tokens, 0),
            })


TaskHandler = Callable[[PLESessionAdapter], Awaitable[str]]


async def handle_ws_connection(ws: Any, handler: TaskHandler) -> None:
    try:
        raw_task = await ws.recv()
        task = json.loads(raw_task)
    except ConnectionClosed:
        return
    except (ValueError, TypeError):
        task = None
    if not isinstance(task, dict) or task.get("type") != "task" or not isinstance(task.get("instruction"), str):
        with contextlib.suppress(ConnectionClosed):
            await ws.send(json.dumps({"type": "error", "message": "expected a task message first"}))
        return
    adapter = PLESessionAdapter(ws, task)
    reader = asyncio.create_task(adapter._reader_loop())
    work = asyncio.create_task(handler(adapter))
    stop = asyncio.create_task(adapter.cancelled.wait())
    try:
        done, _ = await asyncio.wait({work, stop}, return_when=asyncio.FIRST_COMPLETED)
        if work in done and not work.cancelled():
            exc = work.exception()
            if exc is None:
                answer = work.result()
                final = answer if isinstance(answer, str) and answer else adapter.final_message
                await adapter.send_frame({"type": "done", "final_message": truncate_final(final)})
            elif isinstance(exc, SessionCancelled):
                final = adapter.final_message or "(stopped: cancelled)"
                await adapter.send_frame({"type": "done", "final_message": truncate_final(final)})
            else:
                print(f"megas-physical error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                if adapter.final_message:
                    await adapter.log(f"harness error after summary: {type(exc).__name__}: {exc}"[:2000])
                    await adapter.send_frame({"type": "done", "final_message": truncate_final(adapter.final_message)})
                else:
                    await adapter.send_frame({"type": "error", "message": f"{type(exc).__name__}: {exc}"[:2000]})
        else:
            # Evaluator sent cancel: 10s total grace window -> wait 2s, cancel, wait 6s, always emit done.
            await asyncio.wait({work}, timeout=2.0)
            if not work.done():
                work.cancel()
                await asyncio.wait({work}, timeout=6.0)
            answer = (
                work.result()
                if work.done() and not work.cancelled() and work.exception() is None
                else None
            )
            final = answer if isinstance(answer, str) and answer else adapter.final_message
            await adapter.send_frame({
                "type": "done",
                "final_message": truncate_final(final or "(stopped: time is up)"),
            })
    except ConnectionClosed:
        pass
    finally:
        for t in (work, stop, reader):
            if not t.done():
                t.cancel()


async def serve_forever(handler: TaskHandler, *, host: str = "0.0.0.0", port: int | None = None) -> None:
    bind_port = int(port or os.environ.get("PORT", "8765"))

    async def on_connect(ws: Any) -> None:
        await handle_ws_connection(ws, handler)

    async with _ws_serve(on_connect, host, bind_port, max_size=MAX_FRAME_BYTES, ping_interval=None):
        print(f"megas-moves-physical listening on {host}:{bind_port}", flush=True)
        await asyncio.Future()


def run_server(handler: TaskHandler, *, host: str = "0.0.0.0", port: int | None = None) -> None:
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve_forever(handler, host=host, port=port))
