#!/usr/bin/env python3
"""Measure serve.py cold-start WebSocket latency, RSS memory, and repo footprint."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

from websockets.asyncio.client import connect as ws_connect


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def measure() -> dict[str, object]:
    repo = Path(__file__).resolve().parents[1]
    source_bytes = sum(
        p.stat().st_size
        for p in repo.rglob("*")
        if p.is_file() and ".git" not in p.parts and ".venv" not in p.parts and "__pycache__" not in p.parts
    )
    venv_bytes = sum(p.stat().st_size for p in (repo / ".venv").rglob("*") if p.is_file()) if (repo / ".venv").exists() else 0
    port = _free_port()
    env = {
        **os.environ,
        "PORT": str(port),
        "MODEL_NAME": "gemini-helium",
        "MODEL_BASE_URL": "http://127.0.0.1:4000/v1",
        "MODEL_API_KEY": "placeholder",
    }
    t0 = time.monotonic()
    proc = subprocess.Popen([sys.executable, str(repo / "serve.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    rss_mib = None
    elapsed_s = None
    try:
        while time.monotonic() - t0 < 30.0:
            try:
                async with ws_connect(f"ws://127.0.0.1:{port}", open_timeout=1.0):
                    elapsed_s = round(time.monotonic() - t0, 3)
                    break
            except OSError:
                await asyncio.sleep(0.05)
        status_path = Path(f"/proc/{proc.pid}/status")
        if status_path.exists():
            rss_kb = next(int(line.split()[1]) for line in status_path.read_text().splitlines() if line.startswith("VmRSS:"))
            rss_mib = round(rss_kb / 1024.0, 2)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    return {
        "startup_latency_sec": elapsed_s,
        "startup_limit_sec": 120,
        "rss_mib": rss_mib,
        "serve_ram_limit_mib": 4096,
        "source_size_mib": round(source_bytes / (1024 * 1024), 3),
        "repo_limit_mib": 1024,
        "venv_size_mib": round(venv_bytes / (1024 * 1024), 2),
        "bundle_packed_limit_mib": 2048,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(measure()), indent=2))
