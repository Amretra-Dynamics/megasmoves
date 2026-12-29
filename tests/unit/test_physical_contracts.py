# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Tests for Megas Moves Physical generic contracts (sync, FSM, safety, recovery, replay, OS v1.1)."""

from __future__ import annotations

import pytest

from megas.adapters.amretra_os import AmretraOSContract
from megas.adapters.base import PhysicalExecutionDisabledError
from megas.physical import (
    ActionState,
    CapabilityDescriptor,
    EquipmentEnvelope,
    OperationRecoveryManager,
    PhysicalActionExecution,
    PhysicalActionRequest,
    PhysicalCapabilityRegistry,
    PhysicalObservation,
    SafetyGuard,
    SafetyInvariant,
    SensorSynchronizer,
    TraceRecorder,
    admit_and_check_action,
    check_equipment_constraints,
    detect_faults,
    replay_trace,
    validate_observation_units,
    verify_physical_outcome,
)


def test_sensor_synchronization_clock_skew_and_stale() -> None:
    sync = SensorSynchronizer(clock_id="sim_clk", max_skew_s=0.2, max_age_s=1.0)
    assert sync.ingest(PhysicalObservation("cam", "world", "other_clk", 5.0, "pose", {"x": 1}))["status"] == "clock_mismatch"
    assert sync.ingest(PhysicalObservation("cam", "world", "sim_clk", 5.0, "pose", {"x": 1}))["accepted"] is True
    assert sync.ingest(PhysicalObservation("cam", "world", "sim_clk", 4.5, "pose", {"x": 0}))["status"] == "out_of_order"
    assert sync.ingest(PhysicalObservation("imu", "world", "sim_clk", 5.1, "accel", {"z": 9.81}))["accepted"] is True
    assert sync.snapshot(["cam", "imu"], now_s=5.2)["status"] == "synchronized"
    assert sync.snapshot(["cam", "imu"], now_s=7.0)["status"] == "stale"
    sync.ingest(PhysicalObservation("lidar", "world", "sim_clk", 5.6, "scan", {"pts": 100}))
    assert sync.snapshot(["cam", "lidar"], now_s=5.7)["status"] == "skew_exceeded"
    assert sync.snapshot(["cam", "missing"], now_s=5.2)["status"] == "uncertain"


def test_capability_discovery_fsm_constraints_and_safety() -> None:
    reg = PhysicalCapabilityRegistry()
    reg.register(CapabilityDescriptor("arm.pick", "1.0.0", "actuator", limits={"max_kg": 10}))
    reg.register(CapabilityDescriptor("cam.rgb", "1.0.0", "sensor", units="px"))
    assert reg.require(["arm.pick", "cam.rgb"])["status"] == "ready"
    assert reg.require(["arm.pick", "lidar"])["status"] == "blocked"

    with pytest.raises(PhysicalExecutionDisabledError):
        PhysicalActionRequest("r1", "run1", "arm.pick", "move", "obj1", {}, source_mode="hardware_live")

    req = PhysicalActionRequest("r1", "run1", "arm.pick", "move", "obj1", {"to": "dock"}, idempotent=False)
    ex = PhysicalActionExecution(req)
    with pytest.raises(ValueError, match="Illegal action transition"):
        ex.transition(ActionState.VERIFIED)
    ex.transition(ActionState.ADMITTED)
    ex.transition(ActionState.SAFETY_CHECKED)
    ex.transition(ActionState.DISPATCHED)
    ex.transition(ActionState.INTERRUPTED, reason="comm drop")
    assert ex.dispatched_once is True

    # Non-idempotent dispatched action must NOT blindly replay
    rec = OperationRecoveryManager()
    ckpt = rec.checkpoint(ex, world_snapshot={"x": 2})
    assert rec.plan_recovery("r1")["action"] == "observe_without_replay"
    ckpt["world_snapshot"]["x"] = 999
    assert rec.plan_recovery("r1")["status"] == "corrupt_checkpoint"

    env = EquipmentEnvelope("rover_1", max_payload_kg=50.0, max_speed_m_s=2.0, min_battery_pct=15.0, max_temp_c=60.0,
                            workspace_min=(0, 0, 0), workspace_max=(10, 10, 3))
    assert check_equipment_constraints(env, payload_kg=20, speed_m_s=1.0, battery_pct=50, temp_c=35, position_xyz=(1, 2, 0))["status"] == "passed"
    assert check_equipment_constraints(env, payload_kg=60, speed_m_s=1.0, battery_pct=50, temp_c=35, position_xyz=(1, 2, 0))["status"] == "failed"
    assert check_equipment_constraints(env, payload_kg=None, speed_m_s=1.0, battery_pct=50, temp_c=35, position_xyz=(1, 2, 0))["status"] == "uncertain"

    guard = SafetyGuard([SafetyInvariant("aisle", "Aisle clear", lambda s: s.get("aisle_clear"))])
    assert guard.evaluate({})["status"] == "uncertain"  # fail-closed
    assert guard.evaluate({"aisle_clear": False})["allowed"] is False
    assert guard.evaluate({"aisle_clear": True})["allowed"] is True
    guard.trigger_estop("obstacle")
    assert guard.evaluate({"aisle_clear": True})["status"] == "blocked_estop"
    with pytest.raises(PermissionError):
        guard.clear_estop(owner_authorized=False)
    guard.clear_estop(owner_authorized=True)
    assert guard.evaluate({"aisle_clear": True})["allowed"] is True


def test_faults_independent_outcome_replay_and_os_v11() -> None:
    faults = detect_faults(elapsed_s=12.0, max_duration_s=10.0, comm_ok=False, interlock_clear=False,
                           sensor_history=[22.0] * 5, constraint_status="failed")
    assert {f.category for f in faults} == {"comm_drop", "interlock", "timeout", "sensor_freeze", "constraint_violation"}

    obs_same = PhysicalObservation("ctrl", "world", "clk", 5.0, "pose", {"target_id": "b1", "zone": "dock"}, run_id="run1")
    obs_ext = PhysicalObservation("ext_cam", "world", "clk", 5.0, "pose", {"target_id": "b1", "zone": "dock"}, run_id="run1")
    assert verify_physical_outcome(run_id="run1", target_id="b1", expected_state={"zone": "dock"},
                                   controller_source="ctrl", observation=obs_same, clock_id="clk", frame_id="world",
                                   started_at_s=1.0, now_s=5.5)["status"] == "uncertain"
    assert verify_physical_outcome(run_id="run1", target_id="b1", expected_state={"zone": "dock"},
                                   controller_source="ctrl", observation=obs_ext, clock_id="clk", frame_id="world",
                                   started_at_s=1.0, now_s=5.5)["status"] == "passed"

    tr = TraceRecorder("run1", seed=42)
    tr.record("move", 1.0, {"dx": 2})
    tr.record("move", 2.0, {"dx": 3})
    exported = tr.export()
    replayed = replay_trace(exported, reducer=lambda s, e: {"x": s.get("x", 0) + e["payload"]["dx"]}, initial_state={"x": 0})
    assert replayed["status"] == "passed" and replayed["final_state"]["x"] == 5
    exported["events"][0]["payload"]["dx"] = 99
    assert replay_trace(exported)["status"] == "failed"

    os_c = AmretraOSContract()
    manifest = os_c.schema_manifest()
    assert manifest["schema"] == "amretra.os-contract/1.1"
    assert manifest["hardware_execution_enabled"] is False
    assert "safety_conditions" in manifest["surfaces"]


def test_malformed_observations_units_admission_cancel_timeout_and_verifier_edges() -> None:
    # Malformed observations rejected fail-closed
    with pytest.raises(ValueError):
        PhysicalObservation("s1", "world", "clk", 1.0, "", {"x": 1.0})
    with pytest.raises(ValueError):
        PhysicalObservation("s1", "world", "clk", -0.1, "temp", {"c": 20.0})
    with pytest.raises(ValueError):
        PhysicalObservation("s1", "world", "clk", 1.0, "temp", {"nested": [float("nan")]})
    with pytest.raises(ValueError):
        SensorSynchronizer(clock_id="clk", max_skew_s=float("inf"))

    # Unit validation
    obs_m = PhysicalObservation("d1", "world", "clk", 1.0, "dist", {"val": 2.0}, unit="m")
    obs_no_u = PhysicalObservation("d2", "world", "clk", 1.0, "dist", {"val": 2.0}, unit="")
    assert validate_observation_units(obs_m, "mm")["status"] == "passed"
    assert validate_observation_units(obs_m, "kg")["status"] == "failed"
    assert validate_observation_units(obs_no_u, "m")["status"] == "uncertain"

    # Full admission gate: capability -> sync -> equipment -> safety
    reg = PhysicalCapabilityRegistry()
    reg.register(CapabilityDescriptor("bot.move", "1.0.0", "actuator"))
    sync = SensorSynchronizer(clock_id="clk", max_skew_s=0.2, max_age_s=1.0)
    sync.ingest(PhysicalObservation("cam", "world", "clk", 10.0, "pose", {"x": 1}, run_id="r1"))
    sync.ingest(PhysicalObservation("imu", "world", "clk", 10.1, "imu", {"ok": True}, run_id="r1"))
    env = EquipmentEnvelope("bot1", max_payload_kg=20.0, max_speed_m_s=1.5, min_battery_pct=20.0, max_temp_c=55.0)
    guard = SafetyGuard([SafetyInvariant("clear", "Path clear", lambda s: s.get("clear"))])

    req_bad_cap = PhysicalActionRequest("a0", "r1", "missing.cap", "move", "obj", {})
    ex0, g0 = admit_and_check_action(req_bad_cap, registry=reg)
    assert g0["allowed"] is False and g0["stage"] == "capability" and ex0.state == ActionState.FAILED

    req = PhysicalActionRequest("a1", "r1", "bot.move", "move", "obj", {"to": "b"}, max_duration_s=5.0)
    ex_skew, g_skew = admit_and_check_action(req, registry=reg, synchronizer=sync, required_sensors=["cam", "imu"], now_s=12.5)
    assert g_skew["allowed"] is False and g_skew["stage"] == "sensor_sync" and ex_skew.state == ActionState.CANCELLED

    ex_eq, g_eq = admit_and_check_action(
        req, registry=reg, synchronizer=sync, required_sensors=["cam", "imu"], now_s=10.2,
        envelope=env, equipment_metrics={"payload_kg": 25.0, "speed_m_s": 1.0, "battery_pct": 80.0, "temp_c": 30.0},
    )
    assert g_eq["allowed"] is False and g_eq["stage"] == "equipment" and ex_eq.state == ActionState.CANCELLED

    ex_safe, g_safe = admit_and_check_action(
        req, registry=reg, synchronizer=sync, required_sensors=["cam", "imu"], now_s=10.2,
        envelope=env, equipment_metrics={"payload_kg": 10.0, "speed_m_s": 1.0, "battery_pct": 80.0, "temp_c": 30.0},
        guard=guard, guard_state={},
    )
    assert g_safe["allowed"] is False and g_safe["stage"] == "safety" and ex_safe.state == ActionState.CANCELLED

    ex_ok, g_ok = admit_and_check_action(
        req, registry=reg, synchronizer=sync, required_sensors=["cam", "imu"], now_s=10.2,
        envelope=env, equipment_metrics={"payload_kg": 10.0, "speed_m_s": 1.0, "battery_pct": 80.0, "temp_c": 30.0},
        guard=guard, guard_state={"clear": True},
    )
    assert g_ok["allowed"] is True and ex_ok.state == ActionState.SAFETY_CHECKED
    # Pre-dispatch cancel vs post-dispatch timeout/cancel
    assert ex_ok.cancel("user_abort")["status"] == "cancelled"

    ex_disp, _ = admit_and_check_action(req, registry=reg)
    ex_disp.transition(ActionState.DISPATCHED)
    flt = ex_disp.check_timeout(8.0)
    assert flt is not None and flt.category == "timeout" and ex_disp.state == ActionState.INTERRUPTED
    assert ex_disp.cancel("late_cancel")["reobserve_required"] is True

    # Verifier false-positive / false-negative guards
    base_kw = dict(run_id="r1", target_id="b1", controller_source="ctrl", clock_id="clk", frame_id="world", started_at_s=1.0, now_s=5.5)
    assert verify_physical_outcome(expected_state={"ok": True}, observation=PhysicalObservation("ext", "world", "clk", 5.0, "pose", {"target_id": "b1", "ok": 1}, run_id="r1"), **base_kw)["status"] == "failed"  # bool != int!
    assert verify_physical_outcome(expected_state={"ok": True}, observation=PhysicalObservation("ext", "world", "clk", 5.0, "pose", {"target_id": "other", "ok": True}, run_id="r1"), **base_kw)["status"] == "uncertain"
    assert verify_physical_outcome(expected_state={"ok": True}, observation=PhysicalObservation("ext", "other_frame", "clk", 5.0, "pose", {"target_id": "b1", "ok": True}, run_id="r1"), **base_kw)["status"] == "uncertain"
    assert verify_physical_outcome(expected_state={"ok": True}, observation=PhysicalObservation("ext", "world", "clk", 0.5, "pose", {"target_id": "b1", "ok": True}, run_id="r1"), **base_kw)["status"] == "uncertain"  # pre-action
    assert verify_physical_outcome(expected_state={"ok": True}, observation=PhysicalObservation("ext", "world", "clk", 6.0, "pose", {"target_id": "b1", "ok": True}, run_id="r1"), **base_kw)["status"] == "uncertain"  # future
    assert verify_physical_outcome(expected_state={"x": float("nan")}, observation=PhysicalObservation("ext", "world", "clk", 5.0, "pose", {"target_id": "b1", "x": 1.0}, run_id="r1"), **base_kw)["status"] == "failed"

    # Trace tampering & replay parity
    tr = TraceRecorder("r1", seed=9)
    tr.record("a", 1.0, {"v": 1})
    tr.record("b", 2.0, {"v": 2})
    bad_dup = tr.export()
    bad_dup["events"].append(dict(bad_dup["events"][-1]))
    assert replay_trace(bad_dup)["status"] == "failed"
    bad_head = tr.export()
    bad_head["head_hash"] = "f" * 64
    assert replay_trace(bad_head)["status"] == "failed"
    assert replay_trace({"schema": "bad/0", "events": []})["status"] == "failed"
    assert replay_trace({"schema": "megas.physical-trace/1", "events": "not-a-list"})["status"] == "failed"
