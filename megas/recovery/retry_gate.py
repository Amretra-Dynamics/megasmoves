# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Exponential-backoff circuit breaker for transient failures.

Provenance: adapted from `megasmoves/worker/megas/auto_retry_gate.py`
(`AuthRetryGate`, commit `a4c229a5`), generalized to engineering runtime failure
categories (model rate limits, timeouts, server errors, tool transport errors).
"""

from __future__ import annotations

import time
from typing import Any

FAILURE_CATEGORIES = frozenset({
    "rate_limit",
    "timeout",
    "server_error",
    "connection_error",
    "tool_transport",
    "stream_cut",
    "capacity_unavailable",
})


class RetryGate:
    """Bounded exponential-backoff gate tracking consecutive failures."""

    def __init__(self, *, minimum: float = 2.0, maximum: float = 120.0, max_retries: int = 5):
        if not 0.0 < minimum <= maximum or max_retries < 0:
            raise ValueError("Invalid RetryGate configuration")
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.max_retries = int(max_retries)
        self.failures = 0
        self.next_try = 0.0
        self.failure_type: str | None = None

    def due(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else float(now)
        return ts >= self.next_try

    def exhausted(self) -> bool:
        return self.failures >= self.max_retries

    def success(self) -> None:
        self.failures = 0
        self.next_try = 0.0
        self.failure_type = None

    def fail(self, reason: str, *, now: float | None = None) -> float:
        """Record failure and return recommended backoff delay in seconds."""
        if reason not in FAILURE_CATEGORIES:
            raise ValueError(f"Unexpected failure category: {reason!r}")
        ts = time.monotonic() if now is None else float(now)
        self.failures = min(32, self.failures + 1)
        delay = min(self.maximum, self.minimum * (2 ** min(self.failures - 1, 10)))
        self.next_try = ts + delay
        self.failure_type = reason
        return delay

    def status(self, now: float | None = None) -> dict[str, Any]:
        ts = time.monotonic() if now is None else float(now)
        if self.failure_type is None:
            return {"status": "healthy", "failures": 0, "retry_after_sec": 0.0, "exhausted": False}
        return {
            "status": self.failure_type,
            "failures": self.failures,
            "max_retries": self.max_retries,
            "retry_after_sec": max(0.0, round(self.next_try - ts, 3)),
            "exhausted": self.exhausted(),
        }
