# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Robot-independent physical execution, safety, synchronization, recovery, and replay contracts."""

from megas.physical.contracts import (
    ActionState,
    CapabilityDescriptor,
    EquipmentEnvelope,
    FaultEvent,
    OperationRecoveryManager,
    PhysicalActionExecution,
    PhysicalActionRequest,
    PhysicalCapabilityRegistry,
    PhysicalObservation,
    SafetyGuard,
    SafetyInvariant,
    SensorSynchronizer,
    TraceRecorder,
    check_equipment_constraints,
    detect_faults,
    replay_trace,
    verify_physical_outcome,
)

__all__ = [
    "ActionState",
    "CapabilityDescriptor",
    "EquipmentEnvelope",
    "FaultEvent",
    "OperationRecoveryManager",
    "PhysicalActionExecution",
    "PhysicalActionRequest",
    "PhysicalCapabilityRegistry",
    "PhysicalObservation",
    "SafetyGuard",
    "SafetyInvariant",
    "SensorSynchronizer",
    "TraceRecorder",
    "check_equipment_constraints",
    "detect_faults",
    "replay_trace",
    "verify_physical_outcome",
]
