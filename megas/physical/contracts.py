# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Generic, robot-independent physical execution infrastructure for Megas Moves Physical.

All execution remains strictly simulated/contract-level here (`PHYSICAL_EXECUTION_ENABLED = False`).
No domain-specific agents (construction/mining/delivery/cleaning) live in this module.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json
import math
from typing import Any, Callable, Mapping, Sequence

from megas.adapters.base import PHYSICAL_EXECUTION_ENABLED, PhysicalExecutionDisabledError

CONTRACT_VERSION = "1.1.0"


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj).encode("utf-8")).hexdigest()


def _has_non_finite(obj: Any) -> bool:
    if isinstance(obj, float):
        return not math.isfinite(obj)
    if isinstance(obj, Mapping):
        return any(_has_non_finite(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(_has_non_finite(v) for v in obj)
    return False


# ---------------------------------------------------------------------------
# 1. Robot-independent observations & 2. Sensor data synchronization
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PhysicalObservation:
    """Normalized, robot-independent sensor observation."""

    sensor_id: str
    frame_id: str
    clock_id: str
    timestamp_s: float
    kind: str
    values: dict[str, Any]
    unit: str = ""
    uncertainty_s: float = 0.0
    source_mode: str = "simulated"  # simulated | fixture | hardware_disabled
    run_id: str = ""

    def __post_init__(self) -> None:
        if not self.sensor_id or not self.frame_id or not self.clock_id or not self.kind:
            raise ValueError("sensor_id, frame_id, clock_id, and kind are required")
        if not math.isfinite(self.timestamp_s) or self.timestamp_s < 0:
            raise ValueError("timestamp_s must be finite and non-negative")
        if not math.isfinite(self.uncertainty_s) or self.uncertainty_s < 0:
            raise ValueError("uncertainty_s must be finite and non-negative")
        if not isinstance(self.values, dict) or _has_non_finite(self.values):
            raise ValueError("values must be a dict containing only finite numbers")
        if self.source_mode not in ("simulated", "fixture", "hardware_disabled"):
            raise ValueError(f"Unsupported observation source_mode: {self.source_mode!r}")


def validate_observation_units(observation: PhysicalObservation, expected_unit: str) -> dict[str, Any]:
    """Check dimensional compatibility between an observation's unit and `expected_unit`."""
    from engineering.common.units import check_dimensional_match

    if not expected_unit:
        return {"compatible": True, "reason": "No expected unit specified", "status": "not_applicable"}
    if not observation.unit:
        return {"compatible": False, "reason": f"Observation {observation.sensor_id!r} missing unit (expected {expected_unit!r})", "status": "uncertain"}
    res = check_dimensional_match(observation.unit, expected_unit)
    return {**res, "status": "passed" if res["compatible"] else "failed"}


class SensorSynchronizer:
    """Aligns multi-sensor observations strictly by clock domain, max skew, and age."""

    def __init__(self, *, clock_id: str, max_skew_s: float = 0.25, max_age_s: float = 2.0):
        if not clock_id:
            raise ValueError("clock_id is required")
        if not math.isfinite(max_skew_s) or max_skew_s < 0 or not math.isfinite(max_age_s) or max_age_s < 0:
            raise ValueError("max_skew_s and max_age_s must be finite and non-negative")
        self.clock_id = clock_id
        self.max_skew_s = max_skew_s
        self.max_age_s = max_age_s
        self._latest: dict[str, PhysicalObservation] = {}

    def ingest(self, obs: PhysicalObservation) -> dict[str, Any]:
        if obs.clock_id != self.clock_id:
            return {"accepted": False, "status": "clock_mismatch", "sensor_id": obs.sensor_id}
        prior = self._latest.get(obs.sensor_id)
        if prior is not None and obs.timestamp_s < prior.timestamp_s:
            return {"accepted": False, "status": "out_of_order", "sensor_id": obs.sensor_id}
        self._latest[obs.sensor_id] = obs
        return {"accepted": True, "status": "ok", "sensor_id": obs.sensor_id}

    def snapshot(self, required_sensors: Sequence[str], *, now_s: float) -> dict[str, Any]:
        if not math.isfinite(now_s) or now_s < 0:
            raise ValueError("now_s must be finite and non-negative")
        missing = [sid for sid in required_sensors if sid not in self._latest]
        if missing:
            return {"status": "uncertain", "reason": "missing_sensors", "missing": missing, "observations": {}}
        selected: dict[str, PhysicalObservation] = {sid: self._latest[sid] for sid in required_sensors}
        stale = [
            sid
            for sid, obs in selected.items()
            if (obs.timestamp_s - obs.uncertainty_s) > now_s
            or (now_s - (obs.timestamp_s - obs.uncertainty_s)) > self.max_age_s
        ]
        if stale:
            return {"status": "stale", "reason": "sensor_age_exceeded", "stale": stale, "observations": {}}
        times = [obs.timestamp_s for obs in selected.values()]
        skew = max(times) - min(times) if times else 0.0
        if skew > self.max_skew_s:
            return {
                "status": "skew_exceeded",
                "reason": f"Sensor skew {skew:.4f} s exceeds limit {self.max_skew_s:.4f} s",
                "skew_s": round(skew, 6),
                "observations": {},
            }
        return {
            "status": "synchronized",
            "clock_id": self.clock_id,
            "skew_s": round(skew, 6),
            "observations": {sid: asdict(obs) for sid, obs in selected.items()},
        }


# ---------------------------------------------------------------------------
# 3. Capability discovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CapabilityDescriptor:
    capability_id: str
    version: str
    kind: str  # sensor | actuator | estimator | planner | sim_tool
    units: str = ""
    limits: dict[str, Any] = field(default_factory=dict)
    safety_class: str = "simulated_only"
    source_mode: str = "simulated"


class PhysicalCapabilityRegistry:
    """Deterministic registry for robot/simulator capability discovery."""

    def __init__(self) -> None:
        self._caps: dict[str, CapabilityDescriptor] = {}

    def register(self, cap: CapabilityDescriptor) -> None:
        if not cap.capability_id or not cap.version:
            raise ValueError("capability_id and version are required")
        self._caps[cap.capability_id] = cap

    def list(self, *, kind: str | None = None) -> list[dict[str, Any]]:
        items = [c for c in self._caps.values() if kind is None or c.kind == kind]
        return [asdict(c) for c in sorted(items, key=lambda c: c.capability_id)]

    def require(self, capability_ids: Sequence[str]) -> dict[str, Any]:
        missing = sorted(cid for cid in capability_ids if cid not in self._caps)
        return {
            "status": "ready" if not missing else "blocked",
            "missing": missing,
            "matched": {cid: asdict(self._caps[cid]) for cid in sorted(capability_ids) if cid in self._caps},
        }


# ---------------------------------------------------------------------------
# 4. Physical action requests & 5. Execution state machine
# ---------------------------------------------------------------------------


class ActionState(str, Enum):
    REQUESTED = "requested"
    ADMITTED = "admitted"
    SAFETY_CHECKED = "safety_checked"
    DISPATCHED = "dispatched"
    OBSERVING = "observing"
    VERIFIED = "verified"
    FAILED = "failed"
    FAULTED = "faulted"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


ALLOWED_TRANSITIONS: dict[ActionState, frozenset[ActionState]] = {
    ActionState.REQUESTED: frozenset({ActionState.ADMITTED, ActionState.FAILED, ActionState.CANCELLED}),
    ActionState.ADMITTED: frozenset({ActionState.SAFETY_CHECKED, ActionState.FAILED, ActionState.CANCELLED}),
    ActionState.SAFETY_CHECKED: frozenset({ActionState.DISPATCHED, ActionState.FAULTED, ActionState.CANCELLED}),
    ActionState.DISPATCHED: frozenset({ActionState.OBSERVING, ActionState.FAULTED, ActionState.INTERRUPTED, ActionState.CANCELLED}),
    ActionState.OBSERVING: frozenset({ActionState.VERIFIED, ActionState.FAILED, ActionState.FAULTED, ActionState.INTERRUPTED}),
    ActionState.VERIFIED: frozenset(),
    ActionState.FAILED: frozenset(),
    ActionState.FAULTED: frozenset({ActionState.CANCELLED}),
    ActionState.CANCELLED: frozenset(),
    ActionState.INTERRUPTED: frozenset({ActionState.OBSERVING, ActionState.CANCELLED, ActionState.FAILED}),
}


@dataclass(frozen=True)
class PhysicalActionRequest:
    request_id: str
    run_id: str
    capability_id: str
    action_type: str
    target_id: str
    parameters: dict[str, Any]
    idempotent: bool = False
    max_duration_s: float = 30.0
    source_mode: str = "simulated"
    preconditions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.request_id or not self.run_id or not self.capability_id or not self.action_type:
            raise ValueError("request_id, run_id, capability_id, and action_type are required")
        if self.source_mode not in ("simulated", "fixture"):
            if PHYSICAL_EXECUTION_ENABLED is False:
                raise PhysicalExecutionDisabledError(
                    f"source_mode={self.source_mode!r} is disabled; only 'simulated' or 'fixture' permitted."
                )
        if not math.isfinite(self.max_duration_s) or self.max_duration_s <= 0:
            raise ValueError("max_duration_s must be positive")

    def digest(self) -> str:
        return _sha256(asdict(self))


class PhysicalActionExecution:
    """Explicit state machine tracking one physical action from request to verified/faulted."""

    def __init__(self, request: PhysicalActionRequest):
        self.request = request
        self.state = ActionState.REQUESTED
        self.history: list[dict[str, Any]] = [{"state": self.state.value, "reason": "created"}]
        self.dispatched_once = False

    def transition(self, next_state: ActionState, *, reason: str = "", evidence: dict[str, Any] | None = None) -> None:
        if next_state not in ALLOWED_TRANSITIONS[self.state]:
            raise ValueError(f"Illegal action transition {self.state.value} -> {next_state.value}")
        self.state = next_state
        if next_state == ActionState.DISPATCHED:
            self.dispatched_once = True
        self.history.append({
            "state": next_state.value,
            "reason": reason,
            "evidence": dict(evidence or {}),
        })

    def cancel(self, reason: str = "cancelled") -> dict[str, Any]:
        """Cancel safely: pre-dispatch -> CANCELLED; post-dispatch -> INTERRUPTED (re-observe required)."""
        if self.state in (ActionState.VERIFIED, ActionState.FAILED, ActionState.CANCELLED):
            return {"status": "terminal", "state": self.state.value, "reobserve_required": False}
        if self.dispatched_once:
            if self.state != ActionState.INTERRUPTED:
                self.transition(ActionState.INTERRUPTED, reason=reason, evidence={"reobserve_required": True})
            return {"status": "interrupted", "state": self.state.value, "reobserve_required": True}
        self.transition(ActionState.CANCELLED, reason=reason)
        return {"status": "cancelled", "state": self.state.value, "reobserve_required": False}

    def check_timeout(self, elapsed_s: float) -> FaultEvent | None:
        """Mark dispatched action INTERRUPTED when `elapsed_s > max_duration_s`."""
        if not math.isfinite(elapsed_s) or elapsed_s < 0:
            raise ValueError("elapsed_s must be finite and non-negative")
        if elapsed_s <= self.request.max_duration_s:
            return None
        ev = FaultEvent(
            f"flt_to_{self.request.request_id}",
            "timeout",
            "critical",
            f"Action {self.request.request_id} elapsed {elapsed_s:.2f}s > {self.request.max_duration_s:.2f}s",
            "Hold safe state and re-observe before any retry",
        )
        if self.state in (ActionState.DISPATCHED, ActionState.OBSERVING):
            self.transition(ActionState.INTERRUPTED, reason=ev.message, evidence={"fault_id": ev.fault_id})
        elif self.state in (ActionState.REQUESTED, ActionState.ADMITTED, ActionState.SAFETY_CHECKED):
            self.transition(ActionState.CANCELLED, reason=ev.message, evidence={"fault_id": ev.fault_id})
        return ev

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": asdict(self.request),
            "request_digest": self.request.digest(),
            "state": self.state.value,
            "dispatched_once": self.dispatched_once,
            "history": list(self.history),
        }


# ---------------------------------------------------------------------------
# 6. Equipment constraints & 7. Safety invariant enforcement
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EquipmentEnvelope:
    equipment_id: str
    max_payload_kg: float
    max_speed_m_s: float
    min_battery_pct: float = 15.0
    max_temp_c: float = 65.0
    workspace_min: tuple[float, float, float] | None = None
    workspace_max: tuple[float, float, float] | None = None


def check_equipment_constraints(
    envelope: EquipmentEnvelope,
    *,
    payload_kg: float | None = None,
    speed_m_s: float | None = None,
    battery_pct: float | None = None,
    temp_c: float | None = None,
    position_xyz: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Fail-closed equipment envelope evaluation (`passed` | `failed` | `uncertain`)."""
    checks: list[dict[str, Any]] = []

    def _check_max(name: str, val: float | None, limit: float, unit: str) -> None:
        if val is None:
            checks.append({"id": name, "status": "uncertain", "reason": f"Missing {name}"})
        elif not math.isfinite(val) or val < 0:
            checks.append({"id": name, "status": "failed", "actual": val, "limit": limit, "unit": unit})
        else:
            checks.append({"id": name, "status": "passed" if val <= limit else "failed", "actual": val, "limit": limit, "unit": unit})

    def _check_min(name: str, val: float | None, limit: float, unit: str) -> None:
        if val is None:
            checks.append({"id": name, "status": "uncertain", "reason": f"Missing {name}"})
        elif not math.isfinite(val):
            checks.append({"id": name, "status": "failed", "actual": val, "limit": limit, "unit": unit})
        else:
            checks.append({"id": name, "status": "passed" if val >= limit else "failed", "actual": val, "limit": limit, "unit": unit})

    _check_max("payload_kg", payload_kg, envelope.max_payload_kg, "kg")
    _check_max("speed_m_s", speed_m_s, envelope.max_speed_m_s, "m/s")
    _check_min("battery_pct", battery_pct, envelope.min_battery_pct, "%")
    _check_max("temp_c", temp_c, envelope.max_temp_c, "C")

    if envelope.workspace_min is not None and envelope.workspace_max is not None:
        if position_xyz is None or len(position_xyz) != 3:
            checks.append({"id": "workspace_bounds", "status": "uncertain", "reason": "Missing 3D position"})
        else:
            in_bounds = all(
                lo <= float(v) <= hi
                for v, lo, hi in zip(position_xyz, envelope.workspace_min, envelope.workspace_max)
            )
            checks.append({"id": "workspace_bounds", "status": "passed" if in_bounds else "failed", "actual": list(position_xyz)})

    if any(c["status"] == "failed" for c in checks):
        status = "failed"
    elif any(c["status"] == "uncertain" for c in checks):
        status = "uncertain"
    else:
        status = "passed"
    return {"equipment_id": envelope.equipment_id, "status": status, "checks": checks}


@dataclass(frozen=True)
class SafetyInvariant:
    invariant_id: str
    description: str
    predicate: Callable[[Mapping[str, Any]], bool | None]  # None => uncertain (fail-closed)
    hard: bool = True


class SafetyGuard:
    """Fail-closed safety gate with latching e-stop."""

    def __init__(self, invariants: Sequence[SafetyInvariant] = ()):
        self.invariants: list[SafetyInvariant] = list(invariants)
        self.estop_latched = False
        self.estop_reason = ""

    def trigger_estop(self, reason: str) -> None:
        self.estop_latched = True
        self.estop_reason = reason

    def clear_estop(self, *, owner_authorized: bool) -> None:
        if not owner_authorized:
            raise PermissionError("Clearing e-stop latch requires explicit owner authorization.")
        self.estop_latched = False
        self.estop_reason = ""

    def evaluate(self, state: Mapping[str, Any]) -> dict[str, Any]:
        if self.estop_latched:
            return {
                "allowed": False,
                "status": "blocked_estop",
                "reason": self.estop_reason or "e-stop latched",
                "checks": [],
            }
        checks = []
        for inv in self.invariants:
            verdict = inv.predicate(state)
            if verdict is True:
                st = "passed"
            elif verdict is False:
                st = "failed"
            else:
                st = "uncertain"
            checks.append({"id": inv.invariant_id, "description": inv.description, "status": st, "hard": inv.hard})
        blocked = any(c["hard"] and c["status"] in ("failed", "uncertain") for c in checks)
        return {
            "allowed": not blocked,
            "status": "passed" if not blocked else ("failed" if any(c["status"] == "failed" for c in checks) else "uncertain"),
            "checks": checks,
        }


def admit_and_check_action(
    request: PhysicalActionRequest,
    *,
    registry: PhysicalCapabilityRegistry,
    synchronizer: SensorSynchronizer | None = None,
    required_sensors: Sequence[str] = (),
    now_s: float = 0.0,
    envelope: EquipmentEnvelope | None = None,
    equipment_metrics: Mapping[str, Any] | None = None,
    guard: SafetyGuard | None = None,
    guard_state: Mapping[str, Any] | None = None,
) -> tuple[PhysicalActionExecution, dict[str, Any]]:
    """Fail-closed admission gate chaining capability, sync, equipment, and safety checks."""
    ex = PhysicalActionExecution(request)
    cap_res = registry.require([request.capability_id])
    if cap_res["status"] != "ready":
        ex.transition(ActionState.FAILED, reason=f"missing capability {cap_res['missing']}", evidence=cap_res)
        return ex, {"allowed": False, "stage": "capability", "status": "blocked", "detail": cap_res}
    ex.transition(ActionState.ADMITTED, reason="capability_ready", evidence={"capability_id": request.capability_id})

    sync_res = None
    if synchronizer is not None and required_sensors:
        sync_res = synchronizer.snapshot(required_sensors, now_s=now_s)
        if sync_res["status"] != "synchronized":
            ex.transition(ActionState.CANCELLED, reason=f"sensor_sync:{sync_res['status']}", evidence=sync_res)
            return ex, {"allowed": False, "stage": "sensor_sync", "status": sync_res["status"], "detail": sync_res}

    eq_res = None
    if envelope is not None:
        eq_res = check_equipment_constraints(envelope, **(dict(equipment_metrics or {})))
        if eq_res["status"] != "passed":
            ex.transition(ActionState.CANCELLED, reason=f"equipment:{eq_res['status']}", evidence=eq_res)
            return ex, {"allowed": False, "stage": "equipment", "status": eq_res["status"], "detail": eq_res}

    safety_res = None
    if guard is not None:
        safety_res = guard.evaluate(guard_state or {})
        if not safety_res["allowed"]:
            ex.transition(ActionState.CANCELLED, reason=f"safety:{safety_res['status']}", evidence=safety_res)
            return ex, {"allowed": False, "stage": "safety", "status": safety_res["status"], "detail": safety_res}

    ex.transition(ActionState.SAFETY_CHECKED, reason="all_gates_passed")
    return ex, {
        "allowed": True,
        "stage": "safety_checked",
        "status": "passed",
        "hardware_execution_enabled": PHYSICAL_EXECUTION_ENABLED,
        "capability": cap_res,
        "sensor_sync": sync_res,
        "equipment": eq_res,
        "safety": safety_res,
    }


# ---------------------------------------------------------------------------
# 8. Failure detection & 9. Interrupted-operation recovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FaultEvent:
    fault_id: str
    category: str  # timeout | sensor_freeze | comm_drop | constraint_violation | interlock
    severity: str  # warning | critical
    message: str
    recovery_hint: str


def detect_faults(
    *,
    elapsed_s: float,
    max_duration_s: float,
    comm_ok: bool,
    interlock_clear: bool,
    sensor_history: Sequence[float] = (),
    freeze_window: int = 5,
    constraint_status: str = "passed",
) -> list[FaultEvent]:
    faults: list[FaultEvent] = []
    if not comm_ok:
        faults.append(FaultEvent("flt_comm", "comm_drop", "critical", "Telemetry/control heartbeat lost", "Hold safe state and re-observe before retry"))
    if not interlock_clear:
        faults.append(FaultEvent("flt_interlock", "interlock", "critical", "Safety interlock active", "Pause actuation and wait for clear signal"))
    if elapsed_s > max_duration_s:
        faults.append(FaultEvent("flt_timeout", "timeout", "critical", f"Elapsed {elapsed_s:.2f}s > {max_duration_s:.2f}s", "Abort action and inspect final state"))
    if len(sensor_history) >= freeze_window and len(set(sensor_history[-freeze_window:])) == 1:
        faults.append(FaultEvent("flt_freeze", "sensor_freeze", "warning", f"Sensor unchanged across {freeze_window} samples", "Cross-check independent observer"))
    if constraint_status == "failed":
        faults.append(FaultEvent("flt_constraint", "constraint_violation", "critical", "Equipment envelope violated", "Stop and replan within limits"))
    return faults


class OperationRecoveryManager:
    """Persists interrupted action state with integrity digest and prevents blind non-idempotent replay."""

    def __init__(self) -> None:
        self._checkpoints: dict[str, dict[str, Any]] = {}

    def checkpoint(self, execution: PhysicalActionExecution, *, world_snapshot: dict[str, Any]) -> dict[str, Any]:
        payload = {"execution": execution.to_dict(), "world_snapshot": world_snapshot}
        record = {**payload, "digest": _sha256(payload)}
        self._checkpoints[execution.request.request_id] = record
        return record

    def plan_recovery(self, request_id: str) -> dict[str, Any]:
        rec = self._checkpoints.get(request_id)
        if rec is None:
            return {"status": "unknown", "action": "halt_and_inspect", "reason": "No checkpoint found"}
        expected = rec.get("digest")
        body = {"execution": rec["execution"], "world_snapshot": rec["world_snapshot"]}
        if _sha256(body) != expected:
            return {"status": "corrupt_checkpoint", "action": "halt_and_escalate", "reason": "Checkpoint digest mismatch"}
        req = rec["execution"]["request"]
        dispatched = bool(rec["execution"]["dispatched_once"])
        if dispatched and not req["idempotent"]:
            return {
                "status": "reobserve_required",
                "action": "observe_without_replay",
                "reason": "Non-idempotent action was already dispatched; blind replay forbidden.",
                "request_id": request_id,
            }
        return {
            "status": "safe_to_retry",
            "action": "retry_from_checkpoint",
            "reason": "Action was not dispatched or is explicitly idempotent.",
            "request_id": request_id,
        }


# ---------------------------------------------------------------------------
# 10. Evidence-backed physical outcome verification
# ---------------------------------------------------------------------------


def verify_physical_outcome(
    *,
    run_id: str,
    target_id: str,
    expected_state: dict[str, Any],
    controller_source: str,
    observation: PhysicalObservation | None,
    clock_id: str,
    frame_id: str,
    started_at_s: float,
    now_s: float,
    max_age_s: float = 2.0,
) -> dict[str, Any]:
    """Verify physical completion ONLY via fresh, independent, frame/clock-matched observation."""
    if observation is None:
        return {"status": "uncertain", "reason": "No independent observation provided"}
    if observation.sensor_id == controller_source:
        return {"status": "uncertain", "reason": "Observer source matches controller; independence not established"}
    if (
        observation.run_id != run_id
        or observation.clock_id != clock_id
        or observation.frame_id != frame_id
    ):
        return {"status": "uncertain", "reason": "Run, clock, or frame mismatch"}
    lo = observation.timestamp_s - observation.uncertainty_s
    hi = observation.timestamp_s + observation.uncertainty_s
    if hi > now_s or (now_s - lo) > max_age_s or lo < started_at_s:
        return {"status": "uncertain", "reason": "Observation outside freshness or operation-time bounds"}
    if observation.values.get("target_id") not in (None, target_id):
        return {"status": "uncertain", "reason": "Observation refers to a different target_id"}
    mismatches = {}
    for k, expected_v in expected_state.items():
        actual_v = observation.values.get(k)
        if _has_non_finite(expected_v) or _has_non_finite(actual_v):
            return {"status": "failed", "reason": f"Non-finite value for field {k!r}"}
        if isinstance(expected_v, bool) != isinstance(actual_v, bool) or actual_v != expected_v:
            mismatches[k] = {"expected": expected_v, "actual": actual_v}
    if mismatches:
        return {"status": "failed", "reason": "Observed state disagrees with expected outcome", "mismatches": mismatches}
    return {
        "status": "passed",
        "observer": observation.sensor_id,
        "source_mode": observation.source_mode,
        "verified_fields": sorted(expected_state),
    }


# ---------------------------------------------------------------------------
# 11. Recording & deterministic hash-chained replay
# ---------------------------------------------------------------------------


class TraceRecorder:
    """Append-only SHA-256 hash-chained recorder for deterministic replay."""

    def __init__(self, run_id: str, *, seed: int = 0, metadata: dict[str, Any] | None = None):
        self.run_id = run_id
        self.seed = seed
        self.metadata = dict(metadata or {})
        self.events: list[dict[str, Any]] = []
        self._prev_hash = "0" * 64

    def record(self, event_type: str, time_s: float, payload: dict[str, Any]) -> dict[str, Any]:
        entry_body = {
            "seq": len(self.events) + 1,
            "event_type": event_type,
            "time_s": round(float(time_s), 6),
            "payload": payload,
            "prev_hash": self._prev_hash,
        }
        digest = _sha256(entry_body)
        entry = {**entry_body, "hash": digest}
        self._prev_hash = digest
        self.events.append(entry)
        return entry

    def export(self) -> dict[str, Any]:
        return {
            "schema": "megas.physical-trace/1",
            "contract_version": CONTRACT_VERSION,
            "run_id": self.run_id,
            "seed": self.seed,
            "metadata": self.metadata,
            "event_count": len(self.events),
            "head_hash": self._prev_hash,
            "events": list(self.events),
        }


def replay_trace(
    trace: dict[str, Any],
    reducer: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    initial_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate hash chain integrity and deterministically replay events through `reducer`."""
    if not isinstance(trace, dict) or trace.get("schema") != "megas.physical-trace/1":
        return {"status": "failed", "reason": "Unsupported trace schema"}
    prev = "0" * 64
    state = dict(initial_state or {})
    events = trace.get("events")
    if not isinstance(events, list):
        return {"status": "failed", "reason": "Trace events must be a list"}
    for idx, ev in enumerate(events, start=1):
        if not isinstance(ev, dict) or _has_non_finite(ev.get("payload")):
            return {"status": "failed", "reason": f"Malformed event at index {idx}"}
        body = {k: ev[k] for k in ("seq", "event_type", "time_s", "payload", "prev_hash") if k in ev}
        if body.get("seq") != idx or body.get("prev_hash") != prev or _sha256(body) != ev.get("hash"):
            return {"status": "failed", "reason": f"Trace integrity failure at event {idx}"}
        prev = ev["hash"]
        if reducer is not None:
            state = reducer(state, ev)
    if prev != trace.get("head_hash"):
        return {"status": "failed", "reason": "Trace head_hash mismatch"}
    return {
        "status": "passed",
        "events_replayed": len(events),
        "head_hash": prev,
        "final_state": state,
    }
