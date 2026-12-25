# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Deterministic offline MatterPkg dependency resolver and canonical SHA-256 lockfiles."""

from __future__ import annotations

import hashlib
import importlib
import json
from typing import Any, Mapping, Sequence

import jsonschema

from matterpkg.runtime.compat import compare_version, version_parts
from matterpkg.runtime.schema import CapabilityPackage

FIXTURE_LOCK_SCHEMA = "matterpkg.fixture-lock/1"
ENGINEERING_LOCK_SCHEMA = "matterpkg.engineering-extension-lock/1-draft"
RESOLVER_VERSION = "0.2.0"


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def create_fixture_lock(
    pkg: dict[str, Any],
    profile: dict[str, Any],
    scene: dict[str, Any],
    resolution: dict[str, Any],
    *,
    resolver_version: str = "0.1.0",
) -> dict[str, Any]:
    """Produce a lockfile identical in structure and digest rules to `MatterPkg/src/lock.mjs`."""
    if resolution.get("status") != "ready" or profile.get("mode") != "fixture":
        raise ValueError("A lock requires an eligible fixture configuration.")
    return {
        "schema": FIXTURE_LOCK_SCHEMA,
        "resolver": resolver_version,
        "application": pkg["id"],
        "workcell": profile["id"],
        "packageDigest": canonical_digest(pkg),
        "profileDigest": canonical_digest(profile),
        "sceneDigest": canonical_digest(scene),
        "bindingsDigest": canonical_digest(resolution["bindings"]),
        "bindings": json.loads(canonical_json(resolution["bindings"])),
    }


def verify_fixture_lock(candidate: dict[str, Any], expected: dict[str, Any]) -> bool:
    if not expected or not candidate or candidate.get("schema") != FIXTURE_LOCK_SCHEMA:
        return False
    return canonical_json(candidate) == canonical_json(expected)


def _satisfies(version: str, constraint: Mapping[str, str]) -> bool:
    if "min" in constraint and constraint["min"] is not None:
        if compare_version(version, constraint["min"]) < 0:
            return False
    if "before" in constraint and constraint["before"] is not None:
        if compare_version(version, constraint["before"]) >= 0:
            return False
    return True


class PackageResolutionError(RuntimeError):
    """Raised when deterministic MatterPkg resolution fails."""


class EngineeringResolver:
    """Offline bundled MatterPkg registry, resolver, lock generator, and operation runner."""

    def __init__(self, packages: Sequence[CapabilityPackage] | None = None, *, environment: str = "ple"):
        self.environment = environment
        self._registry: dict[str, CapabilityPackage] = {}
        if packages is None:
            from matterpkg.packages.catalog import BUNDLED_PACKAGES

            packages = BUNDLED_PACKAGES
        for pkg in packages:
            self.register(pkg)

    def register(self, pkg: CapabilityPackage) -> None:
        if pkg.id in self._registry:
            raise ValueError(f"Duplicate MatterPkg package id: {pkg.id}")
        self._registry[pkg.id] = pkg

    def list_packages(self) -> list[dict[str, Any]]:
        return [self._registry[k].manifest() for k in sorted(self._registry)]

    def get(self, package_id: str) -> CapabilityPackage:
        if package_id not in self._registry:
            raise PackageResolutionError(f"Unknown MatterPkg package: {package_id}")
        return self._registry[package_id]

    def resolve(
        self,
        requested: Sequence[str] | Mapping[str, Mapping[str, str]],
        *,
        available_memory_mib: int = 2048,
        environment: str | None = None,
    ) -> dict[str, Any]:
        """Deterministically resolve transitive dependencies, detecting cycles & incompatibilities."""
        env = environment or self.environment
        reqs: dict[str, Mapping[str, str]] = (
            {pid: {} for pid in requested} if not isinstance(requested, Mapping) else dict(requested)
        )
        checks: list[dict[str, Any]] = []
        resolved: dict[str, CapabilityPackage] = {}
        order: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(pid: str, constraint: Mapping[str, str], parent: str | None) -> None:
            if pid in visiting:
                checks.append({
                    "id": f"cycle:{pid}",
                    "status": "incompatible",
                    "reason": f"Cyclic dependency detected involving {pid} (from {parent}).",
                })
                return
            pkg = self._registry.get(pid)
            if pkg is None:
                checks.append({
                    "id": f"package:{pid}",
                    "status": "missing",
                    "reason": f"Package {pid} is not bundled in the offline MatterPkg registry.",
                })
                return
            version_parts(pkg.version)
            if constraint and not _satisfies(pkg.version, constraint):
                checks.append({
                    "id": f"version:{pid}",
                    "status": "incompatible",
                    "reason": f"{pid} {pkg.version} does not satisfy {dict(constraint)} (required by {parent or 'root'}).",
                })
                return
            if env not in pkg.environments:
                checks.append({
                    "id": f"env:{pid}",
                    "status": "incompatible",
                    "reason": f"{pid} does not support environment {env!r}.",
                })
                return
            req_mib = int(pkg.resources.get("minFreeMiB", 0))
            if available_memory_mib < req_mib:
                checks.append({
                    "id": f"resource:{pid}",
                    "status": "incompatible",
                    "reason": f"{pid} requires {req_mib} MiB, only {available_memory_mib} MiB available.",
                })
                return
            if pid in visited:
                return
            visiting.add(pid)
            for dep_id in sorted(pkg.dependencies):
                visit(dep_id, pkg.dependencies[dep_id], pid)
            visiting.remove(pid)
            visited.add(pid)
            resolved[pid] = pkg
            order.append(pid)
            checks.append({
                "id": f"package:{pid}",
                "status": "pass",
                "reason": f"{pid} {pkg.version} resolved offline for {env}.",
                "version": pkg.version,
            })

        for pid in sorted(reqs):
            visit(pid, reqs[pid], None)

        ready = all(c["status"] == "pass" for c in checks) and bool(reqs)
        if not reqs:
            ready = True
        lock = None
        if ready:
            pinned = {
                pid: {
                    "version": resolved[pid].version,
                    "manifestDigest": canonical_digest(resolved[pid].manifest()),
                }
                for pid in sorted(resolved)
            }
            lock = {
                "schema": ENGINEERING_LOCK_SCHEMA,
                "resolver": RESOLVER_VERSION,
                "environment": env,
                "order": order,
                "packages": pinned,
                "lockDigest": canonical_digest({"env": env, "order": order, "packages": pinned}),
            }
        return {
            "status": "ready" if ready else "blocked",
            "environment": env,
            "order": order if ready else [],
            "checks": checks,
            "lock": lock,
        }

    def verify_lock(self, lock: dict[str, Any]) -> bool:
        if not isinstance(lock, dict) or lock.get("schema") != ENGINEERING_LOCK_SCHEMA:
            return False
        pkgs = lock.get("packages") or {}
        expected = self.resolve(list(pkgs.keys()), environment=lock.get("environment") or self.environment)
        return expected["status"] == "ready" and canonical_json(expected["lock"]) == canonical_json(lock)

    def invoke(self, package_id: str, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate inputs against package schema, execute locally, and validate outputs."""
        res = self.resolve([package_id])
        if res["status"] != "ready":
            return {
                "ok": False,
                "error_code": "missing_dependency",
                "error": f"Package {package_id} failed offline resolution",
                "checks": res["checks"],
            }
        pkg = self.get(package_id)
        op = next((o for o in pkg.operations if o.name == operation), None)
        if op is None:
            return {
                "ok": False,
                "error_code": "invalid_input",
                "error": f"Unknown operation {operation!r} in package {package_id}",
            }
        try:
            jsonschema.validate(instance=payload, schema=op.input_schema)
        except jsonschema.ValidationError as exc:
            return {
                "ok": False,
                "error_code": "invalid_input",
                "error": f"Input validation failed for {package_id}.{operation}: {exc.message}",
            }
        mod_name, fn_name = op.handler.split(":", 1)
        fn = getattr(importlib.import_module(mod_name), fn_name)
        try:
            output = fn(**payload)
        except (ValueError, ZeroDivisionError, KeyError, TypeError) as exc:
            return {
                "ok": False,
                "error_code": "physical_limit_error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "error_code": "execution_error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        try:
            jsonschema.validate(instance=output, schema=op.output_schema)
        except jsonschema.ValidationError as exc:
            return {
                "ok": False,
                "error_code": "execution_error",
                "error": f"Output schema mismatch for {package_id}.{operation}: {exc.message}",
            }
        return {
            "ok": True,
            "package": package_id,
            "version": pkg.version,
            "operation": operation,
            "lockDigest": res["lock"]["lockDigest"] if res["lock"] else None,
            "result": output,
        }
