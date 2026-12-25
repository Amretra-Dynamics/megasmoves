# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Future Amretra OS execution boundary contract (physical execution DISABLED)."""

from __future__ import annotations

from typing import Any

from megas.adapters.base import (
    PHYSICAL_EXECUTION_CONTRACT_VERSION,
    PHYSICAL_EXECUTION_ENABLED,
    PhysicalExecutionDisabledError,
    PhysicalExecutionEnvelope,
)


class AmretraOSContract:
    """Interface stub for future Amretra OS integration without implementing the OS."""

    contract_version = PHYSICAL_EXECUTION_CONTRACT_VERSION
    physical_execution_enabled = PHYSICAL_EXECUTION_ENABLED

    def capabilities(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "mode": "simulation_contract_only",
            "physical_execution_enabled": False,
            "requires_safety_interlock": True,
            "requires_estop": True,
            "requires_human_authorization": True,
        }

    def submit_envelope(self, envelope: PhysicalExecutionEnvelope) -> dict[str, Any]:
        if envelope.physical_execution_enabled:
            raise PhysicalExecutionDisabledError("Physical execution is disabled.")
        return {
            "accepted": False,
            "mode": "dry_run_contract_validated",
            "contract_version": envelope.contract_version,
            "safety_status": envelope.safety_status,
            "reason": "Amretra OS physical runtime is not attached; envelope validated only.",
        }

    def execute_physical(self, *_args: Any, **_kwargs: Any) -> None:
        raise PhysicalExecutionDisabledError(
            "Direct physical execution is unconditionally disabled in this submission."
        )
