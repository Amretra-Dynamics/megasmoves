from __future__ import annotations

import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import time

import websockets
from websockets.asyncio.client import connect as ws_connect
import pytest


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_serve_startup_latency_memory_and_repo_size() -> None:
    repo = Path(__file__).resolve().parents[2]
    # Repo size excluding .venv must stay far below PLE 1 GiB limit
    total = sum(
        p.stat().st_size
        for p in repo.rglob("*")
        if p.is_file() and ".venv" not in p.parts and ".git" not in p.parts and "__pycache__" not in p.parts
    )
    assert total < 50 * 1024 * 1024, f"Repo unexpectedly large: {total} bytes"

    port = _free_port()
    env = {
        **os.environ,
        "PORT": str(port),
        "MODEL_NAME": "gemini-helium",
        "MODEL_BASE_URL": "http://127.0.0.1:4000/v1",
        "MODEL_API_KEY": "test-placeholder",
    }
    t0 = time.monotonic()
    proc = subprocess.Popen([sys.executable, str(repo / "serve.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        connected = False
        while time.monotonic() - t0 < 15.0:
            try:
                async with ws_connect(f"ws://127.0.0.1:{port}", open_timeout=1.0):
                    connected = True
                    break
            except OSError:
                await __import__("asyncio").sleep(0.1)
        elapsed = time.monotonic() - t0
        assert connected, "serve.py failed to accept WebSocket within 15s (limit 120s)"
        assert elapsed < 15.0
        # Read RSS from /proc/<pid>/status on Linux
        status_file = Path(f"/proc/{proc.pid}/status")
        if status_file.exists():
            rss_kb = next(int(line.split()[1]) for line in status_file.read_text().splitlines() if line.startswith("VmRSS:"))
            assert rss_kb < 512 * 1024, f"RSS too high: {rss_kb} KiB (limit 4 GiB)"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
