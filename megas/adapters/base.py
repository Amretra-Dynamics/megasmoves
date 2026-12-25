# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Versioned environment and physical execution contracts.

Physical execution is strictly DISABLED for this competition harness.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

PHYSICAL_EXECUTION_CONTRACT_VERSION = "1.0.0"
PHYSICAL_EXECUTION_ENABLED = False


class PhysicalExecutionDisabledError(PermissionError):
    """Raised whenever any caller attempts to invoke live physical actuation."""


@dataclass(frozen=True)
class ExecResult:
    exit_code: int
    output: str
    truncated: bool = False
    timed_out: bool = False


class EnvironmentAdapter(ABC):
    """Stable interface isolating Megas Moves runtime from host/container specifics."""

    name: str
    workdir: str
    mcp_servers: list[dict[str, Any]]

    @abstractmethod
    def time_left(self) -> float | None: ...

    @abstractmethod
    async def exec(self, command: str, timeout_sec: int = 120) -> ExecResult: ...

    @abstractmethod
    async def read_file(self, path: str) -> bytes: ...

    @abstractmethod
    async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int: ...

    @abstractmethod
    async def http(
        self,
        url: str,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        timeout_sec: int = 120,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def log(self, text: str) -> None: ...

    @abstractmethod
    async def usage(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> None: ...


@dataclass(frozen=True)
class PhysicalExecutionEnvelope:
    """Versioned contract separating engineering intent from hardware execution.

    Establishes compatibility with future Amretra OS without coupling Megas Moves
    to device-specific drivers or enabling physical actuation.
    """

    contract_version: str = PHYSICAL_EXECUTION_CONTRACT_VERSION
    engineering_intent: str = ""
    mission_plan_digest: str = ""
    capabilities_required: tuple[str, ...] = ()
    observations: dict[str, Any] = field(default_factory=dict)
    simulated_actions: tuple[dict[str, Any], ...] = ()
    execution_feedback: dict[str, Any] = field(default_factory=dict)
    verification_results: tuple[dict[str, Any], ...] = ()
    safety_status: str = "physical_disabled_simulation_only"
    fault_state: str | None = None
    physical_execution_enabled: bool = PHYSICAL_EXECUTION_ENABLED

    def __post_init__(self) -> None:
        if self.physical_execution_enabled:
            raise PhysicalExecutionDisabledError(
                "Physical hardware execution is disabled in Megas Moves Physical v0.1.0."
            )
