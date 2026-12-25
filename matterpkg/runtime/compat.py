# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Python-native port of Amretra-Dynamics/MatterPkg core resolver & verifier.

Provenance: ported from `/home/devone/Documents/Kiroween/MatterPkg/src/matterpkg.mjs`
and `src/admission.mjs` (commit `db16f23`, Apache-2.0). Never connects to or commands
physical hardware; user-supplied claims are not authenticated.
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

MODES = frozenset({"fixture", "controller-simulated", "hardware-observed"})
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_MAX_SAFE_INT = (1 << 53) - 1


def _is_record(value: Any) -> bool:
    return isinstance(value, dict)


def _is_token(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 180 and value.strip() == value


def _is_nonnegative(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def _dict(value: Any, label: str) -> dict[str, Any]:
    if not _is_record(value):
        raise TypeError(f"{label} must be an object.")
    return value


def _ident(value: Any, label: str) -> str:
    if not _is_token(value):
        raise TypeError(f"{label} must be a nonempty bounded string.")
    return value


def version_parts(value: Any) -> tuple[int, int, int]:
    if not _is_token(value) or not SEMVER_RE.fullmatch(value):
        raise TypeError("Versions must use major.minor.patch with nonnegative integers.")
    parts = tuple(int(p) for p in value.split("."))
    if not all(0 <= p <= _MAX_SAFE_INT for p in parts):
        raise OverflowError("Version component out of range.")
    return parts  # type: ignore[return-value]


def compare_version(left: str, right: str) -> int:
    a, b = version_parts(left), version_parts(right)
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def _enforce_fields(obj: dict[str, Any], allowed: list[str] | set[str], name: str) -> None:
    unknown = sorted(k for k in obj if k not in allowed)
    if unknown:
        raise TypeError(f"Unsupported {name} field: {', '.join(unknown)}.")


def _check(check_id: str, status: str, reason: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {"id": check_id, "status": status, "reason": reason, "evidence": evidence}


def _step_requirements(steps: Any) -> set[str]:
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise TypeError("recipe.steps must have between 1 and 64 operations.")
    needs: set[str] = set()
    has_reading = False
    for step in steps:
        _dict(step, "recipe step")
        op = step.get("op")
        if op == "read":
            _enforce_fields(step, ["op", "field"], "read operation")
            field = _ident(step.get("field"), "read.field")
            if field in {"__proto__", "constructor", "prototype"}:
                raise TypeError("Unsupported read field.")
            needs.add(f"read-{field}")
            has_reading = True
        elif op == "route":
            _enforce_fields(step, ["op", "by"], "route operation")
            if not has_reading:
                raise TypeError("route requires a preceding read.")
            by = _dict(step.get("by"), "route.by")
            if not by or not all(_is_token(k) and _is_token(v) for k, v in by.items()):
                raise TypeError("route.by needs named destinations.")
            needs.add("transfer-block")
        elif op == "move":
            _enforce_fields(step, ["op", "to"], "move operation")
            _ident(step.get("to"), "move.to")
            needs.add("transfer-block")
        elif op == "count":
            _enforce_fields(step, ["op"], "count operation")
            if not has_reading:
                raise TypeError("count requires a preceding read.")
        else:
            raise TypeError(f"Unsupported operation: {op!r}.")
    return needs


def _normalize_legacy_v1(pkg: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(pkg.get("software"), list) or not isinstance(pkg.get("capabilities"), list):
        raise TypeError("Schema 1 requires software and capabilities lists.")
    software: dict[str, Any] = {}
    for dep in pkg["software"]:
        _dict(dep, "software dependency")
        _enforce_fields(dep, ["id", "min", "before"], "software dependency")
        sid = _ident(dep.get("id"), "software id")
        if sid in software:
            raise TypeError("Duplicate software requirement.")
        software[sid] = {"min": dep.get("min"), "before": dep.get("before")}
    recipe = _dict(pkg.get("simulation"), "simulation")
    _enforce_fields(recipe, ["scene", "forEach", "read", "move", "destinationByValue"], "v1 simulation")
    requires: list[str] = []
    max_item_g = None
    for cap in pkg["capabilities"]:
        _dict(cap, "capability")
        allowed = ["id", "evidence", "minItemG"] if cap.get("id") == "transfer-block" else ["id", "evidence"]
        _enforce_fields(cap, allowed, "capability")
        cid = _ident(cap.get("id"), "capability id")
        if cap.get("evidence") != "fixture-tested":
            raise TypeError("Unsupported schema 1 recipe or evidence policy.")
        requires.append(cid)
        if cid == "transfer-block":
            max_item_g = cap.get("minItemG")
    if recipe.get("read") != "read-color" or recipe.get("move") != "transfer-block":
        raise TypeError("Unsupported schema 1 recipe or evidence policy.")
    return {
        **pkg,
        "software": software,
        "requires": requires,
        "fixtureSceneId": _ident(recipe.get("scene"), "simulation.scene"),
        "maxItemG": max_item_g,
        "recipe": {
            "from": recipe.get("forEach"),
            "steps": [
                {"op": "read", "field": "color"},
                {"op": "route", "by": recipe.get("destinationByValue")},
            ],
        },
    }


def normalize_package(input_pkg: Any) -> dict[str, Any]:
    _dict(input_pkg, "package")
    schema = input_pkg.get("schema")
    if schema is not None and schema not in (1, 2):
        raise TypeError("Unsupported package schema.")
    header = ["schema", "id", "version", "name", "description", "environment", "resources", "software", "metadata"]
    extra = ["capabilities", "simulation"] if schema == 1 else ["requires", "maxItemG", "recipe"]
    _enforce_fields(input_pkg, header + extra, "package")
    pkg = _normalize_legacy_v1(input_pkg) if schema == 1 else input_pkg
    _ident(pkg.get("id"), "package.id")
    version_parts(pkg.get("version"))
    _dict(pkg.get("software"), "package.software")
    requires = pkg.get("requires")
    if not isinstance(requires, list) or not all(_is_token(r) for r in requires) or len(set(requires)) != len(requires):
        raise TypeError("requires must contain unique capability names.")
    recipe = _dict(pkg.get("recipe"), "recipe")
    _enforce_fields(recipe, ["from", "steps"], "recipe")
    _ident(recipe.get("from"), "recipe.from")
    for cap in _step_requirements(recipe.get("steps")):
        if cap not in requires:
            raise TypeError(f"The recipe needs an explicit {cap} requirement.")
    if "transfer-block" in requires and not _is_nonnegative(pkg.get("maxItemG")):
        raise TypeError("Transfer requires a finite, nonnegative maxItemG.")
    if "environment" in pkg and pkg["environment"] is not None:
        env = _dict(pkg["environment"], "environment")
        if any(k != "surface" for k in env) or not _is_token(env.get("surface")):
            raise TypeError("Unsupported environment constraint.")
    if "resources" in pkg and pkg["resources"] is not None:
        res = _dict(pkg["resources"], "resources")
        if any(k != "minFreeMiB" for k in res) or not _is_nonnegative(res.get("minFreeMiB")):
            raise TypeError("Unsupported resources constraint.")
    return pkg


def software_check(sid: str, version_range: Any, installed: Any) -> dict[str, Any]:
    _ident(sid, "software id")
    _dict(version_range, "software range")
    has_min = "min" in version_range and version_range["min"] is not None
    has_before = "before" in version_range and version_range["before"] is not None
    if not has_min and not has_before:
        raise TypeError(f"Missing version bounds for {sid}.")
    if any(k not in ("min", "before") for k in version_range):
        raise TypeError(f"Unknown version constraint for {sid}.")
    if has_min:
        version_parts(version_range["min"])
    if has_before:
        version_parts(version_range["before"])
    if has_min and has_before and compare_version(version_range["min"], version_range["before"]) >= 0:
        raise TypeError(f"Empty version interval for {sid}.")
    evidence = {
        "installed": installed if installed is not None else None,
        "min": version_range.get("min"),
        "before": version_range.get("before"),
    }
    status = "pass"
    reason = f"{sid} {installed} satisfies the requested version interval."
    if installed is None:
        status = "missing"
        reason = f"{sid} is absent from the installed software inventory."
    else:
        version_parts(installed)
        if (has_min and compare_version(installed, version_range["min"]) < 0) or (
            has_before and compare_version(installed, version_range["before"]) >= 0
        ):
            status = "incompatible"
            reason = f"{sid} {installed} falls outside the requested version interval."
    return _check(f"software:{sid}", status, reason, evidence)


def _adapter_kind(profile: dict[str, Any], provider: Any) -> str:
    adapters = profile.get("adapters")
    if not adapters or provider not in adapters:
        return "logical"
    adapter = _dict(adapters[provider], "adapter")
    return _ident(adapter.get("kind"), "adapter.kind")


def _load_check(pkg: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    tool = _dict(profile.get("tool") or {}, "tool")
    limit = _dict(profile.get("limit") or {}, "limit")
    provider = profile["providers"].get("transfer-block")
    evidence = {
        "objectG": pkg.get("maxItemG"),
        "toolId": tool.get("id"),
        "toolG": tool.get("massG"),
        "profileMode": profile["mode"],
        "limitG": limit.get("maxTotalG"),
        "appliesTo": limit.get("toolId"),
        "source": limit.get("source"),
        "verified": limit.get("verified") is True,
        "sourceMode": limit.get("mode", profile["mode"]),
        "transferProvider": provider,
        "mechanism": _adapter_kind(profile, provider),
    }
    if not _is_token(tool.get("id")) or not _is_nonnegative(tool.get("massG")):
        return _check("load", "unverified", "The installed tool identity or mass is unknown.", evidence)
    if limit.get("verified") is not True or not _is_token(limit.get("source")) or not _is_nonnegative(limit.get("maxTotalG")):
        return _check("load", "unverified", "A confirmed, sourced gross load limit is required.", evidence)
    if limit.get("toolId") != tool.get("id") or evidence["sourceMode"] != profile["mode"]:
        return _check("load", "unverified", "The load evidence belongs to a different tool or execution environment.", evidence)
    gross = float(pkg["maxItemG"]) + float(tool["massG"])
    if not math.isfinite(gross) or gross > float(limit["maxTotalG"]):
        return _check(
            "load",
            "incompatible",
            f"Tool plus workpiece ({gross} g) exceeds the confirmed limit ({limit['maxTotalG']} g).",
            evidence,
        )
    if profile["mode"] != "fixture":
        return _check(
            "load",
            "unverified",
            "A nominal mass limit alone cannot establish the physical tool and center-of-gravity envelope.",
            evidence,
        )
    return _check(
        "load",
        "pass",
        f"Tool plus workpiece ({gross} g) fits the fixture limit ({limit['maxTotalG']} g).",
        evidence,
    )


def resolve_package(input_pkg: Any, profile: Any) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    try:
        pkg = normalize_package(input_pkg)
        _dict(profile, "profile")
        _ident(profile.get("id"), "profile.id")
        if profile.get("mode") not in MODES:
            raise TypeError("Unsupported execution environment.")
        if profile.get("adapters") is not None:
            _dict(profile["adapters"], "profile.adapters")
        if pkg.get("schema") == 1 and profile["mode"] != "fixture":
            raise TypeError("Schema 1 is fixture-scoped.")
        sw = _dict(profile.get("software"), "profile.software")
        providers = _dict(profile.get("providers"), "profile.providers")
        for sid in sorted(pkg["software"]):
            checks.append(software_check(sid, pkg["software"][sid], sw.get(sid)))
        bindings: dict[str, str] = {}
        for cid in sorted(pkg["requires"]):
            provider = providers.get(cid)
            present = _is_token(provider)
            mechanism = _adapter_kind(profile, provider) if present else None
            allowed = ("logical", "pick-place", "slide") if cid == "transfer-block" else ("logical", "observe")
            supported = mechanism in allowed
            status = "missing" if not present else ("pass" if supported else "incompatible")
            reason = (
                f"No installed provider offers {cid}."
                if not present
                else (
                    f"{cid} is offered by {provider}."
                    if supported
                    else f"{provider} has an unsupported mechanism for {cid}."
                )
            )
            checks.append(
                _check(f"capability:{cid}", status, reason, {"provider": provider if present else None, "mode": profile["mode"], "mechanism": mechanism})
            )
            if present:
                bindings[cid] = provider
        if "transfer-block" in pkg["requires"]:
            checks.append(_load_check(pkg, profile))
        if pkg.get("environment"):
            observed = (profile.get("environment") or {}).get("surface")
            req_surface = pkg["environment"]["surface"]
            status = "unverified" if not _is_token(observed) else ("pass" if observed == req_surface else "incompatible")
            checks.append(_check("environment:surface", status, "Compare the required and reported surface.", {"required": req_surface, "observed": observed}))
        if pkg.get("resources"):
            observed = (profile.get("resources") or {}).get("freeMiB")
            req_mib = pkg["resources"]["minFreeMiB"]
            status = "unverified" if not _is_nonnegative(observed) else ("pass" if observed >= req_mib else "incompatible")
            checks.append(_check("resource:memory", status, "Compare required and reported free memory.", {"requiredMiB": req_mib, "observedMiB": observed}))
        ready = all(c["status"] == "pass" for c in checks)
        return {"status": "ready" if ready else "blocked", "checks": checks, "bindings": bindings if ready else {}}
    except Exception as exc:
        checks.append(_check("input", "incompatible", str(exc), {}))
        return {"status": "blocked", "checks": checks, "bindings": {}}


def verify_task_outcome(goal: Any, controller: Any, observation: Any) -> dict[str, Any]:
    """Independent observation verification matching MatterPkg `verifyTaskOutcome`."""
    motion = controller.get("status") if _is_record(controller) and _is_token(controller.get("status")) else "unknown"

    def ans(task: str, reason: str) -> dict[str, str]:
        return {"motion": motion, "task": task, "reason": reason}

    if (
        not _is_record(goal)
        or not all(_is_token(goal.get(k)) for k in ("runId", "objectId", "frame", "destination", "clock"))
        or goal.get("mode") not in MODES
        or not _is_nonnegative(goal.get("nowMs"))
        or not _is_nonnegative(goal.get("maxAgeMs"))
        or (goal.get("startedAtMs") is not None and (not _is_nonnegative(goal.get("startedAtMs")) or goal["startedAtMs"] > goal["nowMs"]))
    ):
        return ans("unknown", "The goal lacks valid identity, execution mode or clock bounds.")
    if goal["mode"] == "hardware-observed" and not _is_nonnegative(goal.get("startedAtMs")):
        return ans("unknown", "A physical task observation requires an attributable operation start time.")
    if not _is_record(observation) or not _is_token(observation.get("source")) or not _is_token(observation.get("location")):
        return ans("unknown", "An independent observation of the object location is required.")
    if (goal.get("observerSource") is not None and goal["observerSource"] != observation["source"]) or (
        _is_record(controller) and _is_token(controller.get("source")) and controller["source"] == observation["source"]
    ):
        return ans("unknown", "The requested independent observation source could not be established.")
    if any(observation.get(k) != goal.get(k) for k in ("runId", "objectId", "frame", "clock", "mode")):
        return ans("unknown", "Observation came from a different run, object, frame, clock or execution environment.")
    obs_time = observation.get("observedAtMs")
    unc = 0.0 if observation.get("uncertaintyMs") is None else observation["uncertaintyMs"]
    if (
        not _is_nonnegative(obs_time)
        or not _is_nonnegative(unc)
        or obs_time + unc > goal["nowMs"]
        or goal["nowMs"] - (obs_time - unc) > goal["maxAgeMs"]
        or (goal.get("startedAtMs") is not None and obs_time - unc < goal["startedAtMs"])
    ):
        return ans("unknown", "Observation age or operation-time bounds could not be verified.")
    if observation["location"] == goal["destination"]:
        return ans("completed", "The observation places the identified object at its requested destination.")
    return ans("failed", "The observation places the identified object at a different destination.")


def native_canonical_json(value: Any) -> str:
    """Port of `MatterPkg/src/native.mjs` `canonicalJson`."""
    import json

    if isinstance(value, list):
        return "[" + ",".join(native_canonical_json(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{native_canonical_json(value[k])}" for k in sorted(value)) + "}"
    return json.dumps(value)


def native_identity_digest(pkg: dict[str, Any]) -> str:
    """Port of `MatterPkg/src/native.mjs` `identityDigest` (`sha256:<64 hex>`)."""
    import hashlib

    subject = {
        "id": pkg["id"],
        "version": pkg["version"],
        "role": pkg["role"],
        "artifacts": [
            {"os": a["os"], "arch": a["arch"], "path": a["path"], "digest": a["digest"]}
            for a in pkg["artifacts"]
        ],
        "admission": pkg.get("admission"),
    }
    return "sha256:" + hashlib.sha256(native_canonical_json(subject).encode("utf-8")).hexdigest()


def verify_native_identity(pkg: dict[str, Any]) -> dict[str, Any]:
    """Port of `MatterPkg/src/native.mjs` `verifyIdentity`."""
    expected = pkg.get("identityDigest")
    if expected is None:
        return {"ok": True}
    actual = native_identity_digest(pkg)
    return {"ok": True} if actual == expected else {"ok": False, "expected": expected, "actual": actual}


def admit_placement(pkg: dict[str, Any], robot: dict[str, Any], mass_g: float | None) -> dict[str, Any]:
    """Port of `MatterPkg/src/admission.mjs`."""
    mass_range = (pkg.get("admission") or {}).get("massRangeG")
    robot_max = robot.get("maxMassG")
    if not isinstance(mass_g, (int, float)) or isinstance(mass_g, bool) or not math.isfinite(mass_g) or mass_g <= 0:
        return {"ok": False, "reason": "mass_not_measured", "massG": None, "limitG": robot_max}
    if mass_range and (mass_g < mass_range["min"] or mass_g > mass_range["max"]):
        return {"ok": False, "reason": "mass_outside_package_range", "massG": mass_g, "limitG": mass_range["max"]}
    if mass_g > robot_max:
        return {"ok": False, "reason": "mass_exceeds_robot_limit", "massG": mass_g, "limitG": robot_max}
    tools = (pkg.get("admission") or {}).get("tools")
    if tools and robot.get("toolId") not in tools:
        return {"ok": False, "reason": "tool_not_admitted", "massG": mass_g, "limitG": robot_max}
    return {"ok": True, "massG": mass_g, "limitG": robot_max}


def run_fixture(input_pkg: Any, profile: Any, scene: Any) -> dict[str, Any]:
    """Execute synthetic fixture scene matching `MatterPkg/src/matterpkg.mjs`."""
    resolution = resolve_package(input_pkg, profile)

    def fail(status: str, reason: str) -> dict[str, Any]:
        return {
            "resolution": resolution,
            "status": status,
            "reason": reason,
            "finalScene": copy.deepcopy(scene),
            "trace": [],
            "counts": {},
        }

    if resolution["status"] != "ready":
        return fail("blocked", "Resolve all package requirements before execution.")
    if profile["mode"] != "fixture":
        return fail("blocked", "Only synthetic fixture runs are available in this runner.")
    try:
        pkg = normalize_package(input_pkg)
        _dict(scene, "scene")
        bins = scene.get("bins")
        if not isinstance(bins, list) or not all(_is_token(b) for b in bins) or len(bins) > 2048 or len(set(bins)) != len(bins) or pkg["recipe"]["from"] not in bins:
            raise TypeError("Scene bins must be unique and include the recipe source.")
        if pkg.get("fixtureSceneId") and pkg["fixtureSceneId"] != scene.get("id"):
            raise TypeError("The v1 fixture scene identity does not match.")
        bin_set = set(bins)
        for step in pkg["recipe"]["steps"]:
            targets = list(step["by"].values()) if step["op"] == "route" else ([step["to"]] if step["op"] == "move" else [])
            if not all(t in bin_set for t in targets):
                raise TypeError("Recipe references an unknown destination bin.")
        objects = scene.get("objects")
        if not isinstance(objects, list) or len(objects) > 2048:
            raise TypeError("A fixture can contain at most 2048 objects.")
        seen: set[str] = set()
        for item in objects:
            _dict(item, "scene object")
            oid = _ident(item.get("id"), "object.id")
            if oid in seen or item.get("location") not in bin_set:
                raise TypeError("Duplicate object ID or unknown initial location.")
            seen.add(oid)
            if item["location"] == pkg["recipe"]["from"] and "transfer-block" in pkg["requires"]:
                if not _is_nonnegative(item.get("massG")) or item["massG"] > pkg["maxItemG"]:
                    raise TypeError("Workpiece mass is missing or exceeds the package bound.")
        world = copy.deepcopy(scene)
        counts: dict[str, int] = {}
        trace: list[dict[str, Any]] = []
        for item in [o for o in world["objects"] if o["location"] == pkg["recipe"]["from"]]:
            value = None
            for step in pkg["recipe"]["steps"]:
                provider = None
                op = step["op"]
                if op == "read":
                    field = step["field"]
                    value = item.get(field)
                    if not _is_token(value):
                        raise TypeError(f"Object {item['id']} has no readable string field {field}.")
                    provider = resolution["bindings"][f"read-{field}"]
                    trace.append({"sequence": len(trace) + 1, "op": op, "phase": "observe", "objectId": item["id"], "location": item["location"], "value": value, "provider": provider, "mode": "fixture"})
                elif op in ("route", "move"):
                    dest = step["by"].get(value) if op == "route" else step["to"]
                    if not dest:
                        raise TypeError(f"No destination is defined for {value}.")
                    provider = resolution["bindings"]["transfer-block"]
                    mech = _adapter_kind(profile, provider)
                    start = item["location"]
                    if mech == "pick-place":
                        item["location"] = None
                        trace.append({"sequence": len(trace) + 1, "op": op, "phase": "lift", "objectId": item["id"], "location": None, "value": value, "provider": provider, "mode": "fixture", "from": start, "held": True})
                        trace.append({"sequence": len(trace) + 1, "op": op, "phase": "carry", "objectId": item["id"], "location": None, "value": value, "provider": provider, "mode": "fixture", "to": dest, "held": True})
                        item["location"] = dest
                        trace.append({"sequence": len(trace) + 1, "op": op, "phase": "place", "objectId": item["id"], "location": dest, "value": value, "provider": provider, "mode": "fixture", "to": dest, "held": False})
                    else:
                        item["location"] = dest
                        trace.append({"sequence": len(trace) + 1, "op": op, "phase": "slide" if mech == "slide" else "relocate", "objectId": item["id"], "location": dest, "value": value, "provider": provider, "mode": "fixture", "from": start, "to": dest, "held": False})
                elif op == "count":
                    counts[str(value)] = counts.get(str(value), 0) + 1
                    trace.append({"sequence": len(trace) + 1, "op": op, "phase": "count", "objectId": item["id"], "location": item["location"], "value": value, "provider": None, "mode": "fixture"})
        return {
            "resolution": resolution,
            "status": "completed",
            "finalScene": world,
            "trace": trace,
            "counts": counts,
            "reason": "The fixture interpreter completed the requested operations.",
        }
    except Exception as exc:
        return fail("failed", str(exc))
