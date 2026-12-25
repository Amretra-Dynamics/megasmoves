# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Persistent dependency-aware engineering task DAG with dynamic revision.

Provenance: adapted and extended from `megasmoves/worker/megas/auto_task_graph.py`,
`task_dependencies.py`, and `work_planning.py` (commit `a4c229a5`).
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass, field
import hashlib
import json
import re
import sqlite3
from typing import Any, Sequence

TASK_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
TASK_STATUSES = frozenset({
    "pending",
    "ready",
    "in_progress",
    "blocked",
    "failed",
    "superseded",
    "verified",
    "completed",
})
DISCIPLINES = frozenset({"common", "mechanical", "electrical", "civil", "structural", "cross_discipline"})


@dataclass
class EngineeringTaskNode:
    id: str
    objective: str
    discipline: str = "common"
    required_inputs: list[str] = field(default_factory=list)
    expected_outputs: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    status: str = "pending"
    verification_criteria: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    retry_history: list[dict[str, Any]] = field(default_factory=list)
    priority: int = 2  # 0=urgent, 1=high, 2=medium, 3=low

    def validate(self) -> None:
        if not TASK_ID_RE.fullmatch(self.id):
            raise ValueError(f"Invalid task id: {self.id!r}")
        if not self.objective.strip():
            raise ValueError(f"Task {self.id} requires a non-empty objective")
        if self.discipline not in DISCIPLINES:
            raise ValueError(f"Invalid discipline {self.discipline!r} on {self.id}")
        if self.status not in TASK_STATUSES:
            raise ValueError(f"Invalid status {self.status!r} on {self.id}")
        if self.id in self.dependencies:
            raise ValueError(f"Task {self.id} cannot depend on itself")
        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError(f"Task {self.id} has duplicate dependencies")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_dependencies(nodes: dict[str, EngineeringTaskNode]) -> None:
    """Validate all dependency targets exist and graph is acyclic (from Megas `auto_task_graph`)."""
    active_ids = {nid for nid, n in nodes.items() if n.status != "superseded"}
    for nid in sorted(active_ids):
        for dep in nodes[nid].dependencies:
            if dep not in nodes:
                raise ValueError(f"Task {nid!r} references missing predecessor {dep!r}")
            if nodes[dep].status == "superseded":
                raise ValueError(f"Active task {nid!r} depends on superseded task {dep!r}")
    visited: set[str] = set()
    visiting: set[str] = set()

    def walk(nid: str) -> None:
        if nid in visiting:
            raise ValueError(f"Task dependency cycle involving {nid!r}")
        if nid in visited:
            return
        visiting.add(nid)
        for dep in nodes[nid].dependencies:
            walk(dep)
        visiting.remove(nid)
        visited.add(nid)

    for nid in sorted(active_ids):
        walk(nid)


class EngineeringTaskGraph:
    """In-memory + optional SQLite-persisted DAG supporting safe evidence-driven revisions."""

    def __init__(self, *, mission_id: str, db_path: str | None = None):
        self.mission_id = mission_id
        self.db_path = db_path
        self.nodes: dict[str, EngineeringTaskNode] = {}
        self.revisions: list[dict[str, Any]] = []
        if db_path:
            self._init_db()

    def _init_db(self) -> None:
        assert self.db_path is not None
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS task_nodes (
                    mission_id TEXT NOT NULL, node_id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (mission_id, node_id))"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS task_revisions (
                    mission_id TEXT NOT NULL, rev INTEGER NOT NULL,
                    before_sha TEXT NOT NULL, after_sha TEXT NOT NULL,
                    reason TEXT NOT NULL, changes TEXT NOT NULL,
                    PRIMARY KEY (mission_id, rev))"""
            )
            conn.commit()

    def persist(self) -> None:
        if not self.db_path:
            return
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("DELETE FROM task_nodes WHERE mission_id=?", (self.mission_id,))
            for nid, node in sorted(self.nodes.items()):
                conn.execute(
                    "INSERT INTO task_nodes (mission_id, node_id, payload) VALUES (?, ?, ?)",
                    (self.mission_id, nid, json.dumps(node.to_dict(), sort_keys=True)),
                )
            for idx, rev in enumerate(self.revisions, 1):
                conn.execute(
                    "INSERT OR REPLACE INTO task_revisions VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        self.mission_id,
                        idx,
                        rev["before_sha"],
                        rev["after_sha"],
                        rev["reason"],
                        json.dumps(rev["changes"], sort_keys=True),
                    ),
                )
            conn.commit()

    def load_from_db(self) -> None:
        if not self.db_path:
            return
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT payload FROM task_nodes WHERE mission_id=? ORDER BY node_id", (self.mission_id,)
            ).fetchall()
            self.nodes = {}
            for (payload,) in rows:
                data = json.loads(payload)
                node = EngineeringTaskNode(**data)
                node.validate()
                self.nodes[node.id] = node
            revs = conn.execute(
                "SELECT before_sha, after_sha, reason, changes FROM task_revisions WHERE mission_id=? ORDER BY rev",
                (self.mission_id,),
            ).fetchall()
            self.revisions = [
                {"before_sha": r[0], "after_sha": r[1], "reason": r[2], "changes": json.loads(r[3])} for r in revs
            ]

    def version_sha(self) -> str:
        body = json.dumps({k: self.nodes[k].to_dict() for k in sorted(self.nodes)}, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def add_node(self, node: EngineeringTaskNode) -> None:
        node.validate()
        if node.id in self.nodes:
            raise ValueError(f"Duplicate task node id: {node.id!r}")
        trial = dict(self.nodes)
        trial[node.id] = node
        validate_dependencies(trial)
        self.nodes[node.id] = node
        self.persist()

    def ready_nodes(self) -> list[EngineeringTaskNode]:
        """Return executable tasks whose dependencies are all verified/completed."""
        done = {"verified", "completed"}
        ready = []
        for node in self.nodes.values():
            if node.status in ("pending", "ready", "blocked"):
                if all(self.nodes[d].status in done for d in node.dependencies):
                    ready.append(node)
        ready.sort(key=lambda n: (n.priority, n.id))
        return ready

    def mark_status(
        self,
        node_id: str,
        status: str,
        *,
        evidence_ref: str | None = None,
        failure_note: str | None = None,
    ) -> None:
        if status not in TASK_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")
        node = self.nodes[node_id]
        if status in ("verified", "completed") and not node.evidence_refs and not evidence_ref:
            raise ValueError(f"Task {node_id!r} cannot be marked {status!r} without evidence_ref")
        node.status = status
        if evidence_ref and evidence_ref not in node.evidence_refs:
            node.evidence_refs.append(evidence_ref)
        if failure_note:
            node.retry_history.append({"status": status, "note": failure_note[:500]})
        self.persist()

    def revise(
        self,
        *,
        reason: str,
        add: Sequence[EngineeringTaskNode] = (),
        rewire: Sequence[dict[str, Any]] = (),
        retire: Sequence[str] = (),
        invalidate_dependents_of: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Apply an atomic revision while preserving verified/attempted audit history."""
        if not reason.strip():
            raise ValueError("Revision requires a non-empty rationale")
        before = self.version_sha()
        # Snapshot before modifying
        backup = {k: EngineeringTaskNode(**json.loads(json.dumps(v.to_dict()))) for k, v in self.nodes.items()}
        try:
            for r_id in retire:
                if r_id not in self.nodes:
                    raise ValueError(f"Cannot retire unknown node {r_id!r}")
                if self.nodes[r_id].status in ("verified", "completed") or self.nodes[r_id].retry_history:
                    raise ValueError(f"Protected node {r_id!r} has historical evidence/attempts and cannot be silently retired")
                self.nodes[r_id].status = "superseded"
            for node in add:
                node.validate()
                if node.id in self.nodes:
                    raise ValueError(f"Cannot add duplicate node {node.id!r}")
                self.nodes[node.id] = node
            for edit in rewire:
                nid = edit["id"]
                if nid not in self.nodes:
                    raise ValueError(f"Cannot rewire unknown node {nid!r}")
                self.nodes[nid].dependencies = list(edit["depends_on"])
                self.nodes[nid].validate()
            # Invalidate downstream tasks when new engineering evidence invalidates an assumption
            invalidated = self._invalidate_downstream(invalidate_dependents_of, reason)
            validate_dependencies(self.nodes)
        except Exception:
            self.nodes = backup
            raise
        after = self.version_sha()
        entry = {
            "before_sha": before,
            "after_sha": after,
            "reason": reason.strip(),
            "changes": {
                "added": [n.id for n in add],
                "rewired": [e["id"] for e in rewire],
                "retired": list(retire),
                "invalidated": invalidated,
            },
        }
        self.revisions.append(entry)
        self.persist()
        return entry

    def _invalidate_downstream(self, roots: Sequence[str], reason: str) -> list[str]:
        invalidated: list[str] = []
        queue = list(roots)
        seen: set[str] = set()
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            for node in self.nodes.values():
                if cur in node.dependencies and node.status in ("verified", "completed", "in_progress"):
                    node.status = "pending"
                    node.retry_history.append({"status": "invalidated", "note": f"Upstream {cur} changed: {reason[:300]}"})
                    invalidated.append(node.id)
                    queue.append(node.id)
        return sorted(invalidated)

    def snapshot(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for n in self.nodes.values():
            counts[n.status] = counts.get(n.status, 0) + 1
        return {
            "mission_id": self.mission_id,
            "version_sha": self.version_sha(),
            "counts": counts,
            "revisions": len(self.revisions),
            "nodes": [self.nodes[k].to_dict() for k in sorted(self.nodes)],
        }
