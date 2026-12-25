# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Sandboxed local workspace adapter for integration and industrial regression tests."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import time
from typing import Any

from megas.adapters.base import EnvironmentAdapter, ExecResult
from megas.adapters.ple.protocol import MAX_READ_BYTES
from megas.context.policy import is_within_workspace, normalize_container_path, validate_command_safety
from megas.vendor.bounded_io import read_bounded_bytes


class LocalWorkspaceAdapter(EnvironmentAdapter):
    """Confines all file and shell operations to a dedicated local test directory."""

    def __init__(self, root: str | Path, *, timeout_sec: float | None = 300.0):
        self.name = "local_workspace"
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.workdir = str(self.root)
        self.mcp_servers: list[dict[str, Any]] = []
        self._deadline = time.monotonic() + timeout_sec if timeout_sec is not None else None
        self.logs: list[str] = []
        self.usage_records: list[dict[str, Any]] = []

    def _resolve_safe(self, path: str) -> Path:
        norm = normalize_container_path(path, self.workdir)
        if not is_within_workspace(norm, self.workdir):
            raise PermissionError(f"Path escapes local workspace root: {path!r}")
        target = Path(norm).resolve()
        if not target.is_relative_to(self.root):
            raise PermissionError(f"Symlink escapes local workspace root: {path!r}")
        return target

    def time_left(self) -> float | None:
        return None if self._deadline is None else self._deadline - time.monotonic()

    async def exec(self, command: str, timeout_sec: int = 120) -> ExecResult:
        ok, reason = validate_command_safety(command)
        if not ok:
            return ExecResult(exit_code=126, output=reason, truncated=False, timed_out=False)
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(self.root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, "HOME": str(self.root)},
        )
        try:
            out_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=max(1, min(timeout_sec, 600)))
            timed_out = False
            code = proc.returncode or 0
        except asyncio.TimeoutError:
            proc.kill()
            out_bytes, _ = await proc.communicate()
            timed_out = True
            code = 124
        max_bytes = 100_000
        truncated = len(out_bytes) > max_bytes
        if truncated:
            half = max_bytes // 2
            out_bytes = out_bytes[:half] + b"\n...[truncated]...\n" + out_bytes[-half:]
        return ExecResult(
            exit_code=code,
            output=out_bytes.decode("utf-8", errors="replace"),
            truncated=truncated,
            timed_out=timed_out,
        )

    async def read_file(self, path: str) -> bytes:
        target = self._resolve_safe(path)
        if not target.is_file():
            raise FileNotFoundError(f"Not a regular file: {path}")
        # Directly reuses verbatim `megasmoves/worker/megas/bounded_io.py`.
        return read_bounded_bytes(target, max_bytes=MAX_READ_BYTES)

    async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
        target = self._resolve_safe(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        mode = "ab" if append else "wb"
        with target.open(mode) as fh:
            fh.write(raw)
        return target.stat().st_size

    async def http(
        self,
        url: str,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        raise PermissionError("MCP HTTP servers are not configured on LocalWorkspaceAdapter")

    async def log(self, text: str) -> None:
        self.logs.append(text[:20_000])

    async def usage(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> None:
        self.usage_records.append({
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_tokens": cache_read_tokens,
        })
