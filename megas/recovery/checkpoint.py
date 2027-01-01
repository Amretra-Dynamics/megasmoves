# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Atomic durable execution checkpoint & stall detector.

Provenance: inspired by `megasmoves/worker/megas/development_continuity.py`
and `agent_tasks.py` atomic write pattern (temp file + fsync + os.replace).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    raw = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".ckpt-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if os.name != "nt":
                os.fchmod(fh.fileno(), 0o600)
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


@dataclass
class ExecutionCheckpoint:
    """Mission continuation state stored safely without leaking secrets."""

    mission_id: str
    stage: str
    revision: int = 0
    completed_steps: list[str] = field(default_factory=list)
    failed_steps: list[dict[str, Any]] = field(default_factory=list)
    deliverables_written: list[str] = field(default_factory=list)
    task_graph_snapshot: dict[str, Any] = field(default_factory=dict)
    verification_summary: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    updated_at: str = field(default_factory=_utc_now)

    def digest(self) -> str:
        body = json.dumps(
            {
                "mission_id": self.mission_id,
                "stage": self.stage,
                "revision": self.revision,
                "completed_steps": self.completed_steps,
                "deliverables_written": self.deliverables_written,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def save(self, path: str | Path) -> str:
        self.revision += 1
        self.updated_at = _utc_now()
        data = asdict(self)
        data["digest"] = self.digest()
        _atomic_write_json(Path(path), data)
        return data["digest"]

    @classmethod
    def load(cls, path: str | Path) -> "ExecutionCheckpoint":
        p = Path(path)
        data = json.loads(p.read_text(encoding="utf-8"))
        saved_digest = data.pop("digest", None)
        ckpt = cls(**data)
        if saved_digest is not None and ckpt.digest() != saved_digest:
            raise ValueError("Checkpoint integrity digest mismatch")
        return ckpt


class ProgressLoopDetector:
    """Detects identical repeated tool calls and prolonged lack of state progress."""

    def __init__(self, *, max_identical_calls: int = 3, max_turns_without_progress: int = 12):
        self.max_identical_calls = max_identical_calls
        self.max_turns_without_progress = max_turns_without_progress
        self._call_history: list[str] = []
        self._turns_since_progress = 0

    def reset(self) -> None:
        """Start a fresh role. Independent reviewers legitimately repeat inspections."""
        self._call_history.clear()
        self.mark_progress()

    def record_call(self, tool_name: str, canonical_args: str, *, made_progress: bool = False) -> dict[str, Any]:
        sig = hashlib.sha256(f"{tool_name}:{canonical_args}".encode("utf-8")).hexdigest()[:16]
        self._call_history.append(sig)
        if len(self._call_history) > 64:
            self._call_history = self._call_history[-64:]
        # Count consecutive identical calls or total repeats in last 10 calls
        recent = self._call_history[-10:]
        repeat_count = recent.count(sig)
        consecutive = 0
        for item in reversed(self._call_history):
            if item == sig:
                consecutive += 1
            else:
                break
        if made_progress:
            self._turns_since_progress = 0
        else:
            self._turns_since_progress += 1
        stalled = (
            consecutive >= self.max_identical_calls
            or repeat_count >= self.max_identical_calls + 1
            or self._turns_since_progress >= self.max_turns_without_progress
        )
        reason = None
        if consecutive >= self.max_identical_calls:
            reason = f"Tool {tool_name!r} called {consecutive} times consecutively with identical arguments."
        elif repeat_count >= self.max_identical_calls + 1:
            reason = f"Tool {tool_name!r} repeated {repeat_count} times in the last 10 calls with identical arguments."
        elif self._turns_since_progress >= self.max_turns_without_progress:
            reason = f"No measurable progress recorded across {self._turns_since_progress} consecutive turns."
        return {"stalled": stalled, "reason": reason, "consecutive_repeats": consecutive, "turns_since_progress": self._turns_since_progress}

    def mark_progress(self) -> None:
        self._turns_since_progress = 0
