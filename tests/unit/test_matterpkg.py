from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from matterpkg.packages.catalog import BUNDLED_PACKAGES
from matterpkg.resolver.resolver import EngineeringResolver, create_fixture_lock, verify_fixture_lock
from matterpkg.runtime.compat import admit_placement, resolve_package, run_fixture, verify_task_outcome
from matterpkg.runtime.schema import CapabilityPackage, OperationSpec


def test_all_14_bundled_packages_resolve_offline() -> None:
    resolver = EngineeringResolver(environment="ple")
    pkgs = resolver.list_packages()
    assert len(pkgs) == 14
    ids = [p["id"] for p in pkgs]
    res = resolver.resolve(ids)
    assert res["status"] == "ready"
    assert res["lock"] is not None
    assert resolver.verify_lock(res["lock"]) is True
    # Tampering lock fails verification
    bad = dict(res["lock"], environment="fixture")
    assert resolver.verify_lock(bad) is False


def test_dependency_cycle_and_missing_package_blocked() -> None:
    dummy_op = OperationSpec("noop", "noop", {"type": "object"}, {"type": "object"}, "matterpkg.packages.handlers:material_lookup")
    p_a = CapabilityPackage("pkg-a", "1.0.0", "A", "A", "common", (dummy_op,), dependencies={"pkg-b": {"min": "1.0.0"}})
    p_b = CapabilityPackage("pkg-b", "1.0.0", "B", "B", "common", (dummy_op,), dependencies={"pkg-a": {"min": "1.0.0"}})
    resolver = EngineeringResolver(packages=[p_a, p_b], environment="ple")
    cyc = resolver.resolve(["pkg-a"])
    assert cyc["status"] == "blocked"
    assert any(c["id"].startswith("cycle:") for c in cyc["checks"])
    miss = resolver.resolve(["nonexistent"])
    assert miss["status"] == "blocked"
    assert any(c["status"] == "missing" for c in miss["checks"])


def test_safe_ast_rejects_code_execution_and_missing_material_unknown() -> None:
    resolver = EngineeringResolver(environment="ple")
    ok = resolver.invoke("numerical-compute", "eval_expression", {"expression": "sqrt(a**2 + b**2)", "variables": {"a": 3, "b": 4}})
    assert ok["ok"] is True and ok["result"]["value"] == 5.0
    evil = resolver.invoke("numerical-compute", "eval_expression", {"expression": "__import__('os').system('echo pwn')"})
    assert evil["ok"] is False
    unk = resolver.invoke("engineering-materials", "lookup", {"material_id": "unobtanium_soil"})
    assert unk["ok"] is True and unk["result"]["status"] == "unknown"


def test_schema2_compat_and_independent_observation_verification() -> None:
    pkg = {
        "schema": 2, "id": "block-sort", "version": "1.0.0",
        "software": {"motion": {"min": "1.0.0", "before": "2.0.0"}},
        "requires": ["read-color", "transfer-block"],
        "maxItemG": 100,
        "recipe": {"from": "tray", "steps": [{"op": "read", "field": "color"}, {"op": "route", "by": {"red": "bin-r"}}]},
    }
    profile = {
        "id": "bench-gripper", "mode": "fixture",
        "software": {"motion": "1.2.0"},
        "providers": {"read-color": "cam-1", "transfer-block": "arm-1"},
        "adapters": {"arm-1": {"kind": "pick-place"}},
        "tool": {"id": "grip-a", "massG": 50},
        "limit": {"toolId": "grip-a", "maxTotalG": 200, "source": "fixture-sheet", "verified": True, "mode": "fixture"},
    }
    scene = {"id": "s1", "bins": ["tray", "bin-r"], "objects": [{"id": "b1", "location": "tray", "color": "red", "massG": 80}]}
    res = resolve_package(pkg, profile)
    assert res["status"] == "ready"
    run = run_fixture(pkg, profile, scene)
    assert run["status"] == "completed" and run["finalScene"]["objects"][0]["location"] == "bin-r"
    lock = create_fixture_lock(pkg, profile, scene, res)
    assert verify_fixture_lock(lock, lock) is True
    # Wrong tool limit provenance -> unverified -> blocked
    bad_profile = {**profile, "limit": {**profile["limit"], "toolId": "other-tool"}}
    assert resolve_package(pkg, bad_profile)["status"] == "blocked"
    # Independent observer must NOT share controller source
    goal = {"runId": "r1", "objectId": "b1", "frame": "world", "destination": "bin-r", "clock": "c1", "mode": "fixture", "nowMs": 1000, "maxAgeMs": 500, "startedAtMs": 200}
    obs_ok = {"runId": "r1", "objectId": "b1", "frame": "world", "clock": "c1", "mode": "fixture", "source": "cam-ext", "location": "bin-r", "observedAtMs": 800}
    obs_same = {**obs_ok, "source": "ctrl-1"}
    assert verify_task_outcome(goal, {"status": "ok", "source": "ctrl-1"}, obs_ok)["task"] == "completed"
    assert verify_task_outcome(goal, {"status": "ok", "source": "ctrl-1"}, obs_same)["task"] == "unknown"
    assert admit_placement({"admission": {"massRangeG": {"min": 10, "max": 200}, "tools": ["g1"]}}, {"maxMassG": 120, "toolId": "g1"}, 137)["ok"] is False


def test_cross_language_lock_digest_parity_with_matterpkg_js() -> None:
    node = shutil.which("node")
    js_lock = Path("/home/devone/Documents/Kiroween/MatterPkg/src/lock.mjs")
    if not node or not js_lock.exists():
        pytest.skip("Node.js or Amretra MatterPkg checkout unavailable")
    pkg = {"schema": 2, "id": "parity", "version": "1.0.0", "software": {"s": {"min": "1.0.0"}}, "requires": ["read-color"], "recipe": {"from": "a", "steps": [{"op": "read", "field": "color"}]}}
    profile = {"id": "p", "mode": "fixture", "software": {"s": "1.0.0"}, "providers": {"read-color": "cam"}}
    scene = {"id": "sc", "bins": ["a"], "objects": []}
    py_lock = create_fixture_lock(pkg, profile, scene, resolve_package(pkg, profile))
    script = (
        f"import {{ createFixtureLock }} from {json.dumps(js_lock.as_uri())};"
        f"import {{ resolvePackage }} from {json.dumps((js_lock.parent / 'matterpkg.mjs').as_uri())};"
        f"const pkg = {json.dumps(pkg)}, prof = {json.dumps(profile)}, sc = {json.dumps(scene)};"
        "const lock = await createFixtureLock(pkg, prof, sc, resolvePackage(pkg, prof));"
        "console.log(JSON.stringify(lock));"
    )
    out = subprocess.check_output([node, "--input-type=module", "-e", script], text=True)
    js_res = json.loads(out)
    assert js_res["packageDigest"] == py_lock["packageDigest"]
    assert js_res["profileDigest"] == py_lock["profileDigest"]
    assert js_res["bindingsDigest"] == py_lock["bindingsDigest"]
