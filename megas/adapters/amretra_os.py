# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Future Amretra OS v1.1 integration contracts (physical execution strictly DISABLED)."""

from __future__ import annotations

from typing import Any

from megas.adapters.base import (
    PHYSICAL_EXECUTION_ENABLED,
    PhysicalExecutionDisabledError,
    PhysicalExecutionEnvelope,
)
from megas.physical.contracts import CONTRACT_VERSION


class AmretraOSContract:
    """Versioned contract bridging future Amretra OS, Amretra Simulation, and Megas Moves Physical.

    Does NOT implement the OS or enable hardware actuation.
    """

    contract_version = CONTRACT_VERSION
    physical_execution_enabled = PHYSICAL_EXECUTION_ENABLED

    def capabilities(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "mode": "simulation_contract_only",
            "physical_execution_enabled": False,
            "requires_safety_interlock": True,
            "requires_estop": True,
            "requires_human_authorization": True,
            "supported_contract_surfaces": [
                "robot_capabilities",
                "sensors",
                "actuators",
                "observations",
                "state",
                "actions",
                "execution_feedback",
                "safety_conditions",
                "diagnostics",
            ],
        }

    def schema_manifest(self) -> dict[str, Any]:
        """Versioned interface schemas for simulation-facing and physical-harness-facing integration."""
        return {
            "schema": "amretra.os-contract/1.1",
            "contract_version": self.contract_version,
            "hardware_execution_enabled": False,
            "surfaces": {
                "robot_capabilities": {"required": ["capability_id", "version", "kind", "limits", "safety_class"]},
                "sensors": {"required": ["sensor_id", "frame_id", "clock_id", "kind", "unit"]},
                "actuators": {"required": ["actuator_id", "capability_id", "limits", "interlock_required"]},
                "observations": {"required": ["sensor_id", "frame_id", "clock_id", "timestamp_s", "values", "source_mode"]},
                "state": {"required": ["run_id", "phase", "timestamp_s", "entities"]},
                "actions": {"required": ["request_id", "run_id", "capability_id", "action_type", "target_id", "idempotent"]},
                "execution_feedback": {"required": ["request_id", "state", "dispatched_once", "history"]},
                "safety_conditions": {"required": ["estop_latched", "interlock_clear", "checks"]},
                "diagnostics": {"required": ["faults", "telemetry", "trace_head_hash"]},
            },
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
