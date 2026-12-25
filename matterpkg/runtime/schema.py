# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""MatterPkg schema 2 base + amretra.engineering/1-draft extension package spec."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Mapping

from matterpkg.runtime.compat import version_parts

# Reconciled with canonical Amretra-Dynamics/MatterPkg (db16f23):
# uses schema 2 envelope metadata + explicit proposed extension tag (not claiming an unmerged upstream schema 3).
CANONICAL_BASE_SCHEMA = 2
ENGINEERING_EXTENSION_ID = "amretra.engineering/1-draft"
ENGINEERING_SCHEMA = "matterpkg.engineering-extension/1-draft"
ALLOWED_ENVIRONMENTS = frozenset({"ple", "devnetsim", "local_workspace", "fixture", "amretra_os_sim"})


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def engineering_identity_digest(manifest_subject: dict[str, Any]) -> str:
    """Matches `MatterPkg/src/native.mjs` `identityDigest` (`sha256:<64 hex>`)."""
    return "sha256:" + hashlib.sha256(_canonical_json(manifest_subject).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class OperationSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    handler: str  # dotted `module:function`
    error_semantics: tuple[str, ...] = ("invalid_input", "missing_evidence", "physical_limit_error", "execution_error")


@dataclass(frozen=True)
class CapabilityPackage:
    """Reusable, versioned, offline-resolvable MatterPkg engineering extension package."""

    id: str
    version: str
    name: str
    description: str
    discipline: str
    operations: tuple[OperationSpec, ...]
    dependencies: Mapping[str, dict[str, str]] = field(default_factory=dict)
    environments: tuple[str, ...] = ("ple", "devnetsim", "local_workspace", "fixture", "amretra_os_sim")
    resources: Mapping[str, Any] = field(default_factory=lambda: {"minFreeMiB": 32, "network": "none", "requiresPhysical": False})
    validation_rules: tuple[str, ...] = ()
    error_semantics: tuple[str, ...] = ("invalid_input", "missing_dependency", "incompatible_version", "missing_evidence")
    test_coverage: str = "unit"
    schema: int = CANONICAL_BASE_SCHEMA
    extension: str = ENGINEERING_EXTENSION_ID
    format: str = ENGINEERING_SCHEMA

    def __post_init__(self) -> None:
        version_parts(self.version)
        if not self.id or not self.operations:
            raise ValueError(f"Package {self.id!r} requires id and at least one operation")
        bad_envs = set(self.environments) - ALLOWED_ENVIRONMENTS
        if bad_envs:
            raise ValueError(f"Package {self.id} has disallowed environments: {sorted(bad_envs)}")
        if self.resources.get("requiresPhysical"):
            raise ValueError(f"Package {self.id}: physical execution is disabled in this release")
        op_names = [o.name for o in self.operations]
        if len(set(op_names)) != len(op_names):
            raise ValueError(f"Duplicate operation names in {self.id}")

    def manifest(self) -> dict[str, Any]:
        ops = [
            {
                "name": o.name,
                "description": o.description,
                "input_schema": o.input_schema,
                "output_schema": o.output_schema,
                "error_semantics": list(o.error_semantics),
            }
            for o in self.operations
        ]
        deps = {k: dict(self.dependencies[k]) for k in sorted(self.dependencies)}
        subject = {
            "id": self.id,
            "version": self.version,
            "discipline": self.discipline,
            "operations": ops,
            "dependencies": deps,
            "resources": dict(self.resources),
        }
        return {
            "schema": self.schema,
            "extension": self.extension,
            "format": self.format,
            "id": self.id,
            "version": self.version,
            "name": self.name,
            "description": self.description,
            "discipline": self.discipline,
            "dependencies": deps,
            "environments": list(self.environments),
            "resources": dict(self.resources),
            "validation_rules": list(self.validation_rules),
            "error_semantics": list(self.error_semantics),
            "test_coverage": self.test_coverage,
            "operations": ops,
            "identityDigest": engineering_identity_digest(subject),
        }
