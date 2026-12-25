#!/usr/bin/env python3
# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Megas Moves Physical — official PLE WebSocket server entrypoint.

Usage (inside PLE serve container):
    /opt/harness/venv/bin/python /opt/harness/src/serve.py
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

# Ensure repo root is importable when invoked from any working directory.
_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from megas.adapters.ple.server import PLESessionAdapter, run_server
from megas.models.provider import ModelProvider
from megas.runtime.engine import MegasPhysicalRuntime


async def solve(session: PLESessionAdapter) -> str:
    provider = ModelProvider()
    state_dir = Path(tempfile.gettempdir()) / "megas-moves-physical"
    state_dir.mkdir(parents=True, exist_ok=True)
    safe_sid = "".join(c for c in (session.session_id or "session") if c.isalnum() or c in "-_")[:64] or "session"
    ckpt_file = state_dir / f"{safe_sid}.checkpoint.json"
    runtime = MegasPhysicalRuntime(
        session,
        provider,
        checkpoint_path=ckpt_file,
        environment_name="ple",
    )
    print(
        f"megas-moves-physical task: workdir={session.workdir} "
        f"model={provider.model_name} mcp_servers={len(session.mcp_servers)}",
        file=sys.stderr,
        flush=True,
    )
    try:
        return await runtime.solve(session.instruction)
    finally:
        # Compliance: never retain copies of task content after session ends.
        ckpt_file.unlink(missing_ok=True)


def main() -> None:
    if os.environ.get("PHYSICAL_EXECUTION_ENABLED", "false").lower() == "true":
        raise SystemExit("Refusing to start: physical execution is disabled in this submission.")
    run_server(solve)


if __name__ == "__main__":
    main()
