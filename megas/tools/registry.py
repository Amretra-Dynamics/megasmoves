# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Unified tool suite exposing task container, MCP, MatterPkg, planning, context, and verification."""

from __future__ import annotations

import hashlib
import io
import json
import posixpath
import re
from typing import Any
import zipfile

from engineering.common.evidence import VerificationCheck
from matterpkg.resolver.resolver import EngineeringResolver
from megas.adapters.base import EnvironmentAdapter
from megas.adapters.ple.mcp import MCPError, StreamableMCPClient
from megas.adapters.ple.protocol import PLEProtocolError, positive_int
from megas.context.extractors import extract_text_from_bytes
from megas.context.fabric import EngineeringContextStore
from megas.context.policy import frame_untrusted_evidence, redact_secrets, validate_command_safety
from megas.planning.task_graph import EngineeringTaskGraph, EngineeringTaskNode
from megas.vendor.mcp_validation import validate_tool_arguments
from megas.verification.engine import (
    NumericBound,
    VerificationReport,
    load_citation_register_rows,
    verify_artifact_bytes,
    verify_citation_register,
    verify_xlsx_against_template,
)

MAX_TOOL_RESULT_CHARS = 30_000
DIRECT_MCP_CHARS = 40_000
_NON_CACHEABLE_EXTRACT_KINDS = frozenset({
    "zip_manifest", "zip_error", "binary_image", "binary_cad", "binary",
    "pdf_error", "docx_error", "xlsx_error", "csv_error",
})
MAX_TOTAL_TOOLS = 128


def _needs_schema_references(schema: Any) -> bool:
    """The local CLI transport accepts only inline JSON schemas."""
    pending = [schema]
    while pending:
        part = pending.pop()
        if isinstance(part, dict):
            if any(key in part for key in ("$ref", "$dynamicRef", "$recursiveRef", "$id")):
                return True
            pending.extend(part.values())
        elif isinstance(part, list):
            pending.extend(part)
    return False


def clip_text(text: str, limit: int = MAX_TOOL_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = limit * 2 // 3
    return f"{text[:head]}\n[... {len(text) - limit} chars cut ...]\n{text[-(limit - head):]}"


def _tool_def(name: str, description: str, required: list[str], **props: Any) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


def core_tool_defs() -> list[dict[str, Any]]:
    return [
        _tool_def("bash", "Run a command inside the offline task container. Files persist, cd/env do not. Declare exact deliverable paths in outputs, relative to the task workdir or absolute.", ["command"],
                  command={"type": "string"}, timeout_sec={"type": "integer"},
                  outputs={"type": "array", "items": {"type": "string"}, "maxItems": 128}),
        _tool_def("read_file", "Read a project file (text, JSON, CSV, PDF, DOCX incl. tables, XLSX formulas/values) wrapped as untrusted evidence.", ["path"],
                  path={"type": "string"}),
        _tool_def("list_files", "List workspace files (populating the engineering workspace inventory).", [],
                  directory={"type": "string"}, max_entries={"type": "integer"}),
        _tool_def("search_files", "Search indexed/text files inside the workspace for a keyword or standard.", ["query"],
                  query={"type": "string"}, directory={"type": "string"}),
        _tool_def("write_file", "Create or overwrite a file in the task container; parent dirs are created automatically.", ["path", "content"],
                  path={"type": "string"}, content={"type": "string"}, append={"type": "boolean"}),
        _tool_def("edit_file", "Replace exact text in a file inside the task container.", ["path", "old_text", "new_text"],
                  path={"type": "string"}, old_text={"type": "string"}, new_text={"type": "string"}, replace_all={"type": "boolean"}),
        _tool_def("matterpkg_list", "List offline bundled MatterPkg engineering capability packages and operations.", []),
        _tool_def("matterpkg_resolve", "Deterministically resolve MatterPkg packages and produce a SHA-256 lock.", ["packages"],
                  packages={"type": "array", "items": {"type": "string"}}),
        _tool_def("matterpkg_run", "Execute a typed deterministic MatterPkg engineering operation locally.", ["package", "operation", "payload"],
                  package={"type": "string"}, operation={"type": "string"}, payload={"type": "object"}),
        _tool_def("context_record", "Record a sourced engineering fact (confirmed/assumed/reference/unknown) in structured indexes.", ["category", "data", "source_ref", "status"],
                  category={"type": "string"}, data={"type": "object"}, source_ref={"type": "string"}, status={"type": "string"}),
        _tool_def("context_query", "Retrieve matching recorded facts and indexed project excerpts around a phrase or engineering term.", ["query"],
                  query={"type": "string"}, max_items={"type": "integer"}),
        _tool_def("mark_document", "Classify a project document's revision/asset scope in context inventory so citation checks catch superseded or other-asset references.", ["path", "status"],
                  path={"type": "string"}, status={"type": "string", "enum": ["unclassified", "governing", "superseded", "other_asset"]},
                  superseded_by={"type": "string"}, asset_scope={"type": "string"}, note={"type": "string"}),
        _tool_def("plan_update", "Manage engineering tasks. Use outputs on node execute to register all required final file paths before drafting. The add action also accepts expected_outputs.", ["action", "node_id"],
                  action={"type": "string", "enum": ["add", "outputs", "status", "snapshot"]}, node_id={"type": "string"},
                  expected_outputs={"type": "array", "items": {"type": "string"}, "maxItems": 128},
                  objective={"type": "string"}, discipline={"type": "string"}, dependencies={"type": "array", "items": {"type": "string"}},
                  status={"type": "string"}, evidence_ref={"type": "string"}, failure_note={"type": "string"}),
        _tool_def("verify_artifact", "Register and validate a deliverable. Sections apply to text, Markdown, PDF and DOCX. For JSON, numeric_bounds checks inclusive limits at JSON pointers (e.g. /samples/0). For XLSX/XLSM, optional template_path checks sheet and header coverage. All registered checks persist through repairs.", ["path"],
                  numeric_bounds={"type": "array", "maxItems": 128, "items": {
                      "type": "object", "required": ["pointer"], "properties": {
                          "pointer": {"type": "string"}, "minimum": {"type": "number"}, "maximum": {"type": "number"},
                      }}},
                  path={"type": "string"}, required_sections={"type": "array", "items": {"type": "string"}},
                  template_path={"type": "string"}),
        _tool_def("verify_register", "Audit a citation/constraint register (CSV, JSON, XLSX, XLSM, or zip_member inside a ZIP) against governing indexed documents and clauses.", ["path"],
                  path={"type": "string"}, zip_member={"type": "string"}, sheet={"type": "string"},
                  document_column={"type": "string"}, clause_column={"type": "string"},
                  min_precision={"type": "number"}),
    ]


READ_ONLY_TOOL_NAMES = frozenset({"bash", "read_file", "list_files", "search_files", "matterpkg_list", "matterpkg_resolve", "matterpkg_run", "context_query", "verify_artifact", "verify_register"})


class ToolRegistry:
    """Executes all built-in, MatterPkg, context, planning, verification, and MCP tools."""

    def __init__(
        self,
        adapter: EnvironmentAdapter,
        resolver: EngineeringResolver,
        context: EngineeringContextStore,
        plan: EngineeringTaskGraph,
        verifier: VerificationReport,
        *,
        finish_margin_sec: float = 180.0,
    ):
        self.adapter = adapter
        self.resolver = resolver
        self.context = context
        self.plan = plan
        self.verifier = verifier
        self.finish_margin_sec = finish_margin_sec
        self.mcp_tools: dict[str, tuple[StreamableMCPClient, dict[str, Any]]] = {}
        self.tool_defs = core_tool_defs()
        self.inline_schemas_only = False
        self.files_written: list[str] = []
        # A command can fail before producing all its declared files. Keep
        # expectations separate from successful writes for checkpoint accuracy.
        self.artifact_requirements: dict[str, tuple[str, ...]] = {}
        self.numeric_requirements: dict[str, tuple[NumericBound, ...]] = {}
        self.template_requirements: dict[str, str] = {}
        self.register_requirements: dict[str, dict[str, Any]] = {}
        # Per-mission, one version per path. Never retain the original bytes.
        self._artifact_results: dict[str, tuple[bytes, tuple[str, ...], tuple[NumericBound, ...], str | None, bytes | None, list[VerificationCheck]]] = {}
        # Per-role deduplication for repeated read_file calls on unchanged bytes.
        self._role_read_cache: dict[str, tuple[str, int, str]] = {}
        # Bounded cross-role cache of extracted text keyed by (sha256_bytes, byte_len, ext).
        self._extract_cache: dict[tuple[bytes, int, str], tuple[str, str]] = {}

    def reset_role_read_cache(self) -> None:
        """Reset per-role read deduplication so independent reviewers read afresh."""
        self._role_read_cache.clear()

    def _container_path(self, path: str) -> str:
        return posixpath.normpath(posixpath.join(self.adapter.workdir, path))

    @property
    def verification_paths(self) -> list[str]:
        return list(dict.fromkeys([*self.artifact_requirements, *self.files_written]))

    @staticmethod
    def _string_list(value: Any, name: str) -> list[str]:
        if not isinstance(value, list) or len(value) > 128 or any(
            not isinstance(item, str) or not item.strip() or "\x00" in item for item in value
        ):
            raise ValueError(f"{name} must be an array of up to 128 nonempty strings")
        return value

    def _discover_template_for(self, path: str) -> tuple[str | None, bool]:
        """Return `(template_path, explicit)` for an XLSX/XLSM deliverable if uniquely resolved."""
        explicit = self.template_requirements.get(path)
        if explicit:
            return explicit, True
        lower = path.lower()
        if not lower.endswith((".xlsx", ".xlsm")):
            return None, False
        base_norm = re.sub(r"[-\s_]+", "_", posixpath.splitext(posixpath.basename(lower))[0]).strip("_")
        tpl_pat = re.compile(r"(?:^|[-_ ])template(?=$|[-_ ])")
        if not base_norm or tpl_pat.search(posixpath.splitext(posixpath.basename(lower))[0]):
            return None, False
        matches: list[str] = []
        for candidate in self.context.inventory:
            cand_lower = candidate.lower()
            if candidate == path or not cand_lower.endswith((".xlsx", ".xlsm")):
                continue
            cand_stem = posixpath.splitext(posixpath.basename(cand_lower))[0]
            if not tpl_pat.search(cand_stem):
                continue
            stripped = re.sub(r"[-\s_]+", "_", tpl_pat.sub("_", cand_stem)).strip("_")
            if stripped == base_norm:
                matches.append(candidate)
        return (matches[0], False) if len(matches) == 1 else (None, False)

    async def check_artifact(self, path: str, *, replace: bool = True) -> list[VerificationCheck]:
        """Replace only this file's prior checks, including stale parse errors."""
        try:
            raw = await self.adapter.read_file(path)
        except Exception as exc:  # adapter transport errors and unavailable files
            self._artifact_results.pop(path, None)
            missing = isinstance(exc, FileNotFoundError) or "no such file" in str(exc).lower()
            checks = [VerificationCheck(
                f"artifact:{path}:read", "artifact", "failed" if missing else "uncertain",
                f"Could not verify {path} ({type(exc).__name__}). Check its existence, size and access.",
                True,
            )]
        else:
            if path not in self.files_written:
                self.files_written.append(path)
            # Commands, MCP and other processes can change files. Read fresh
            # bytes every time, reusing only the expensive parse of equal bytes.
            digest = hashlib.sha256(raw).digest()
            requirements = self.artifact_requirements.get(path, ())
            bounds = self.numeric_requirements.get(path, ())
            template_path, template_explicit = self._discover_template_for(path)
            tpl_raw: bytes | None = None
            tpl_digest: bytes | None = None
            tpl_err: VerificationCheck | None = None
            if template_path:
                try:
                    tpl_raw = await self.adapter.read_file(template_path)
                    tpl_digest = hashlib.sha256(tpl_raw).digest()
                except Exception as exc:  # noqa: BLE001
                    if template_explicit:
                        tpl_err = VerificationCheck(
                            f"artifact:{path}:template", "artifact", "uncertain",
                            f"Could not read template {template_path} ({type(exc).__name__})", True,
                        )
                    template_path = None
            cached = self._artifact_results.get(path)
            if tpl_err is None and cached is not None and cached[:5] == (digest, requirements, bounds, template_path, tpl_digest):
                checks = list(cached[5])
            else:
                checks = verify_artifact_bytes(path, raw, required_sections=requirements, numeric_bounds=bounds)
                if tpl_err is not None:
                    checks.append(tpl_err)
                elif template_path and tpl_raw is not None:
                    checks.extend(verify_xlsx_against_template(path, raw, template_path, tpl_raw))
                self._artifact_results[path] = (digest, requirements, bounds, template_path, tpl_digest, list(checks))
        if replace:
            self.verifier.checks = [
                c for c in self.verifier.checks if c.check_id.rpartition(":")[0] != f"artifact:{path}"
            ]
        self.verifier.extend(checks)
        return checks

    async def check_register(self, key: str, *, replace: bool = True) -> VerificationCheck:
        """Load and audit a registered citation/constraint register against indexed docs."""
        spec = self.register_requirements[key]
        path = spec["path"]
        zip_member = spec.get("zip_member")
        check_id = f"register:{key}"
        try:
            data = await self.adapter.read_file(path)
            target_name = path
            if zip_member:
                with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                    info = zf.getinfo(zip_member)
                    if info.file_size > 8 * 1024**2:
                        raise ValueError(f"zip member {zip_member!r} exceeds 8 MB limit")
                    data = zf.read(info)
                target_name = zip_member
            rows, err = load_citation_register_rows(
                target_name,
                data,
                sheet=spec.get("sheet"),
                document_column=spec.get("document_column"),
                clause_column=spec.get("clause_column"),
            )
            if err:
                check = VerificationCheck(check_id, "requirements", "uncertain", f"Register audit skipped for {target_name}: {err}", True)
            else:
                base = verify_citation_register(rows, self.context, min_precision=spec["min_precision"])
                check = VerificationCheck(
                    check_id, base.category, base.status, base.summary,
                    base.hard_constraint, base.expected, base.actual, base.unit, base.evidence_refs,
                )
        except (FileNotFoundError, KeyError) as exc:
            check = VerificationCheck(
                check_id, "requirements", "failed",
                f"Register file or ZIP member missing for {key} ({type(exc).__name__}: {exc})", True,
            )
        except Exception as exc:  # noqa: BLE001
            check = VerificationCheck(
                check_id, "requirements", "uncertain",
                f"Could not audit register {key} ({type(exc).__name__})", True,
            )
        if replace:
            self.verifier.checks = [c for c in self.verifier.checks if c.check_id != check_id]
        self.verifier.add(check)
        return check

    async def discover_mcp(self) -> str:
        for spec in self.adapter.mcp_servers:
            client = StreamableMCPClient(self.adapter, spec)
            try:
                await client.initialize()
                tools = await client.list_tools()
            except (PLEProtocolError, MCPError, RuntimeError, ValueError) as exc:
                await self.adapter.log(f"MCP server {client.name} unavailable: {exc}")
                continue
            for t in tools:
                raw_name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{client.name}__{t['name']}")
                name = raw_name[:64]
                n = 1
                while name in self.mcp_tools:
                    n += 1
                    name = f"{raw_name[:63 - len(str(n))]}_{n}"
                self.mcp_tools[name] = (client, t)
            await self.adapter.log(f"MCP server {client.name}: discovered {len(tools)} tools")
        if not self.mcp_tools:
            return ""
        funcs = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": (t.get("description") or t["name"])[:1024],
                    "parameters": {k: v for k, v in (t.get("inputSchema") or {}).items() if k != "$schema"} or {"type": "object", "properties": {}},
                },
            }
            for name, (_, t) in self.mcp_tools.items()
        ]
        needs_wrapper = self.inline_schemas_only and _needs_schema_references(funcs)
        if not needs_wrapper and len(json.dumps(funcs)) <= DIRECT_MCP_CHARS and len(self.tool_defs) + len(funcs) <= MAX_TOTAL_TOOLS:
            self.tool_defs.extend(funcs)
            return "\nTask MCP tools are directly available as <server>__<tool>."
        self.tool_defs.extend([
            _tool_def("mcp_find", "Search task MCP tools by keyword.", ["query"], query={"type": "string"}),
            _tool_def("mcp_call", "Call a task MCP tool discovered via mcp_find.", ["tool", "arguments"],
                      tool={"type": "string"}, arguments={"type": "object"}),
        ])
        by_srv: dict[str, list[str]] = {}
        for name, (client, _) in self.mcp_tools.items():
            by_srv.setdefault(client.name, []).append(name)
        catalog = "\n".join(f"- {s}: {', '.join(ns)}" for s, ns in by_srv.items())
        return f"\nTask MCP servers available (use mcp_find then mcp_call):\n{catalog}"

    def defs_for_role(self, *, read_only: bool = False) -> list[dict[str, Any]]:
        if not read_only:
            return list(self.tool_defs)
        out = [t for t in self.tool_defs if t["function"]["name"] in READ_ONLY_TOOL_NAMES or t["function"]["name"] in ("mcp_find",)]
        return out

    async def execute(self, name: str, args: dict[str, Any], *, reserve_sec: float | None = None) -> str:
        # Arguments can contain entire private documents, commands or program text.
        await self.adapter.log(redact_secrets(f"tool:{name}"))
        try:
            reserve = self.finish_margin_sec if reserve_sec is None else reserve_sec
            left = self.adapter.time_left()
            cap = 600 if left is None else max(1, min(600, int(left - reserve)))
            if name == "mcp_find":
                return self._mcp_find(str(args.get("query", "")))
            if name == "mcp_call":
                target = str(args.get("tool", ""))
                inner = args.get("arguments") or {}
                if isinstance(inner, str):
                    inner = json.loads(inner)
                if target not in self.mcp_tools:
                    return f"error: unknown MCP tool {target!r}; use mcp_find"
                client, t = self.mcp_tools[target]
                validate_tool_arguments(t["name"], t.get("inputSchema") or {"type": "object"}, inner)
                return clip_text(redact_secrets(await client.call_tool_text(t["name"], inner)))
            if name in self.mcp_tools:
                client, t = self.mcp_tools[name]
                validate_tool_arguments(t["name"], t.get("inputSchema") or {"type": "object"}, args)
                return clip_text(redact_secrets(await client.call_tool_text(t["name"], args)))

            if name == "bash":
                cmd = str(args.get("command", ""))
                safe, reason = validate_command_safety(cmd)
                if not safe:
                    return f"error: {reason}"
                outputs = self._string_list(args.get("outputs", []), "outputs")
                for output in outputs:
                    self.artifact_requirements.setdefault(self._container_path(output), ())
                timeout = positive_int(args.get("timeout_sec", 120), 120, cap)
                res = await self.adapter.exec(cmd, timeout_sec=timeout)
                note = " (timed out)" if res.timed_out else ""
                return clip_text(redact_secrets(f"exit code {res.exit_code}{note}\n{res.output or '(no output)'}"))
            if name == "list_files":
                target = self._container_path(str(args.get("directory") or "."))
                limit = positive_int(args.get("max_entries", 200), 200, 1000)
                import shlex
                cmd = f"find {shlex.quote(target)} -maxdepth 5 -type f -not -path '*/.git/*' -printf '%s\\t%p\\n' 2>/dev/null | head -n {limit}"
                res = await self.adapter.exec(cmd, timeout_sec=min(30, cap))
                entries = []
                for line in res.output.splitlines():
                    parts = line.split("\t", 1)
                    if len(parts) == 2 and parts[0].isdigit():
                        self.context.register_file(parts[1], size_bytes=int(parts[0]))
                        entries.append({"path": parts[1], "size_bytes": int(parts[0]), "type": self.context.inventory[parts[1]].file_type})
                return clip_text(json.dumps({"directory": target, "count": len(entries), "files": entries}, indent=2))
            if name == "search_files":
                import shlex
                target = self._container_path(str(args.get("directory") or "."))
                query = str(args["query"])
                cmd = f"grep -rniI --max-count=5 -F -- {shlex.quote(query)} {shlex.quote(target)} 2>/dev/null | head -n 100"
                res = await self.adapter.exec(cmd, timeout_sec=min(30, cap))
                return clip_text(redact_secrets(res.output or "(no matches)"))
            if name == "read_file":
                cpath = self._container_path(str(args["path"]))
                data = await self.adapter.read_file(cpath)
                raw_digest = hashlib.sha256(data).digest()
                digest = raw_digest.hex()[:16]
                prev = self._role_read_cache.get(cpath)
                if prev is not None and prev[:2] == (digest, len(data)):
                    return (
                        f"[unchanged since earlier read in this role: path={cpath}, extracted={prev[2]}, "
                        f"bytes={len(data)}, sha256={digest}. Use context_query for targeted excerpts.]"
                    )
                ext = posixpath.splitext(cpath.lower())[1]
                cache_key = (raw_digest, len(data), ext)
                extracted = self._extract_cache.get(cache_key)
                if extracted is None:
                    text, kind = extract_text_from_bytes(cpath, data)
                    if kind not in _NON_CACHEABLE_EXTRACT_KINDS:
                        if len(self._extract_cache) >= 32:
                            self._extract_cache.pop(next(iter(self._extract_cache)))
                        self._extract_cache[cache_key] = (text, kind)
                else:
                    text, kind = extracted
                self.context.ingest_document(cpath, text, trust="untrusted_project_file")
                self._role_read_cache[cpath] = (digest, len(data), kind)
                header = f"[extracted={kind}, bytes={len(data)}]\n"
                return clip_text(header + frame_untrusted_evidence(cpath, text))
            if name == "write_file":
                cpath = self._container_path(str(args["path"]))
                size = await self.adapter.write_file(cpath, str(args["content"]), append=bool(args.get("append", False)))
                if cpath not in self.files_written:
                    self.files_written.append(cpath)
                return f"wrote {size} bytes to {cpath}"
            if name == "edit_file":
                cpath = self._container_path(str(args["path"]))
                old = str(args["old_text"])
                new = str(args["new_text"])
                text = (await self.adapter.read_file(cpath)).decode("utf-8")
                count = text.count(old) if old else 0
                if count == 0:
                    return f"error: old_text not found in {cpath}"
                if count > 1 and not args.get("replace_all"):
                    return f"error: old_text occurs {count} times in {cpath}; add context or set replace_all=true"
                await self.adapter.write_file(cpath, text.replace(old, new, -1 if args.get("replace_all") else 1))
                if cpath not in self.files_written:
                    self.files_written.append(cpath)
                return f"replaced {count if args.get('replace_all') else 1} occurrence(s) in {cpath}"
            if name == "matterpkg_list":
                summary = [
                    {"id": p["id"], "version": p["version"], "discipline": p["discipline"], "operations": [o["name"] for o in p["operations"]]}
                    for p in self.resolver.list_packages()
                ]
                return clip_text(json.dumps(summary, indent=2))
            if name == "matterpkg_resolve":
                return clip_text(json.dumps(self.resolver.resolve(args["packages"]), indent=2))
            if name == "matterpkg_run":
                return clip_text(json.dumps(self.resolver.invoke(args["package"], args["operation"], args["payload"]), indent=2))
            if name == "context_record":
                entry = self.context.record_item(args["category"], args["data"], source_ref=args["source_ref"], status=args["status"])
                return json.dumps(entry, indent=2)
            if name == "context_query":
                query = str(args["query"])
                count = positive_int(args.get("max_items", 8), 8, 20)
                return clip_text(json.dumps(self.context.query(query, max_items=count), ensure_ascii=False))
            if name == "mark_document":
                cpath = self._container_path(self._string_list([args["path"]], "path")[0])
                entry = self.context.mark_document_status(
                    cpath,
                    status=str(args["status"]),
                    superseded_by=str(args.get("superseded_by") or ""),
                    asset_scope=str(args.get("asset_scope") or ""),
                    note=str(args.get("note") or ""),
                )
                return json.dumps({
                    "path": entry.path, "doc_status": entry.doc_status,
                    "superseded_by": entry.superseded_by, "asset_scope": entry.asset_scope, "note": entry.note,
                }, indent=2)
            if name == "plan_update":
                return self._plan_update(args)
            if name == "verify_artifact":
                cpath = self._container_path(self._string_list([args["path"]], "path")[0])
                sections = self._string_list(args.get("required_sections", []), "required_sections")
                specs = args.get("numeric_bounds", [])
                if not isinstance(specs, list) or len(specs) > 128:
                    raise ValueError("numeric_bounds must be an array of up to 128 limits")
                if specs and not cpath.lower().endswith(".json"):
                    raise ValueError("numeric_bounds requires a JSON file")
                tpl = args.get("template_path")
                if tpl is not None:
                    tpl_str = self._string_list([tpl], "template_path")[0]
                    if not cpath.lower().endswith((".xlsx", ".xlsm")):
                        raise ValueError("template_path requires an XLSX or XLSM file")
                    self.template_requirements[cpath] = self._container_path(tpl_str)
                bounds = tuple(NumericBound.parse(item) for item in specs)
                prior_bounds = self.numeric_requirements.get(cpath, ())
                self.numeric_requirements[cpath] = tuple(dict.fromkeys([*prior_bounds, *bounds]))
                previous = self.artifact_requirements.get(cpath, ())
                self.artifact_requirements[cpath] = tuple(dict.fromkeys([*previous, *sections]))
                checks = await self.check_artifact(cpath)
                return clip_text(json.dumps([c.to_dict() for c in checks]))
            if name == "verify_register":
                cpath = self._container_path(self._string_list([args["path"]], "path")[0])
                zip_member = str(args["zip_member"]).strip() if args.get("zip_member") else None
                min_prec = float(args.get("min_precision", 0.60))
                if not (0.0 <= min_prec <= 1.0):
                    raise ValueError("min_precision must be between 0.0 and 1.0")
                key = f"{cpath}::{zip_member}" if zip_member else cpath
                self.register_requirements[key] = {
                    "path": cpath,
                    "zip_member": zip_member,
                    "sheet": str(args["sheet"]).strip() if args.get("sheet") else None,
                    "document_column": str(args["document_column"]).strip() if args.get("document_column") else None,
                    "clause_column": str(args["clause_column"]).strip() if args.get("clause_column") else None,
                    "min_precision": min_prec,
                }
                check = await self.check_register(key)
                return clip_text(json.dumps(check.to_dict()))
            return f"error: unknown tool {name!r}"
        except (PLEProtocolError, MCPError, KeyError, TypeError, ValueError, FileNotFoundError, PermissionError) as exc:
            return f"error: {type(exc).__name__}: {exc}"

    def _plan_update(self, args: dict[str, Any]) -> str:
        action = args.get("action")
        if action == "snapshot":
            return json.dumps(self.plan.snapshot(), indent=2)
        if action in ("add", "outputs"):
            paths = self._string_list(args.get("expected_outputs", []), "expected_outputs")
            outputs = list(dict.fromkeys(self._container_path(path) for path in paths))
            if action == "add":
                node = EngineeringTaskNode(
                    id=args["node_id"],
                    objective=args["objective"],
                    discipline=args.get("discipline", "common"),
                    dependencies=list(args.get("dependencies") or []),
                    expected_outputs=outputs,
                )
                self.plan.add_node(node)
            else:
                if not outputs:
                    raise ValueError("outputs requires expected_outputs")
                node = self.plan.nodes[args["node_id"]]
                node.expected_outputs = list(dict.fromkeys([*node.expected_outputs, *outputs]))
                self.plan.persist()
            for path in outputs:
                self.artifact_requirements.setdefault(path, ())
            return json.dumps(node.to_dict(), indent=2)
        if action == "status":
            self.plan.mark_status(
                args["node_id"],
                args["status"],
                evidence_ref=args.get("evidence_ref"),
                failure_note=args.get("failure_note"),
            )
            return json.dumps(self.plan.nodes[args["node_id"]].to_dict(), indent=2)
        return f"error: unknown plan_update action {action!r}"

    def _mcp_find(self, query: str) -> str:
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

        def score(item: tuple[str, tuple[StreamableMCPClient, dict[str, Any]]]) -> int:
            name, (_, t) = item
            hay = f"{name} {t.get('description') or ''}".lower()
            return (query == name) * 100 + sum(w in name.lower() for w in words) * 3 + sum(w in hay for w in words)

        best = [item for item in sorted(self.mcp_tools.items(), key=score, reverse=True)[:8] if score(item) > 0]
        if not best:
            return f"no MCP tool matches {query!r}"
        return clip_text("\n\n".join(
            f"{name}: {(t.get('description') or '')[:400]}\nparameters: {json.dumps(t.get('inputSchema') or {})}"
            for name, (_, t) in best
        ))
