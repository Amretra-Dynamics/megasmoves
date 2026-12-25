# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Thin compatibility adapter to invoke Megas Moves Digital capabilities as tools.

Governing boundary:
- Megas Moves Digital and Megas Moves Physical maintain independent harness
  architectures (separate reasoning, planning, orchestration, context, and
  verification).
- Outside Kaggle PLE (e.g., local desktop or DevNetSim runs), the physical
  harness may discover and invoke existing digital software capabilities
  (desktop automation, browser, terminal, work-document tools, granted MCP
  plugins) strictly through an MCP tool-caller interface — WITHOUT importing
  Megas Moves Digital's operator, Firebase auth, or orchestration runtime.
- Inside Kaggle PLE (`environment == "ple"`), this bridge is unconditionally
  disabled so no private services or remote operators are ever reachable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from megas.vendor.mcp_validation import validate_tool_arguments

# Known Megas Moves Digital MCP capability prefixes exposed by `megasmoves`.
DIGITAL_TOOL_PREFIXES: tuple[str, ...] = (
    "linux_ui_",
    "linux_file_picker_",
    "linux_desktop_",
    "browser_",
    "chrome_",
    "terminal_",
    "megas_work_document_",
    "megas_plugin_call",
    "megas_skill_",
)


class DigitalBridgeDisabledInPLEError(PermissionError):
    """Raised whenever code attempts to invoke Digital host tools during PLE evaluation."""


@dataclass(frozen=True)
class DigitalToolDescriptor:
    name: str
    description: str
    input_schema: dict[str, Any]
    source_system: str = "megasmoves_digital_mcp"


class DigitalCapabilityBridge:
    """Zero-orchestration-coupling MCP tool bridge for Megas Moves Digital software capabilities."""

    def __init__(
        self,
        *,
        environment: str,
        list_tools_fn: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
        call_tool_fn: Callable[[str, dict[str, Any]], Awaitable[Any]] | None = None,
        allowed_prefixes: tuple[str, ...] = DIGITAL_TOOL_PREFIXES,
    ) -> None:
        self.environment = str(environment).strip().lower()
        self._list_tools_fn = list_tools_fn
        self._call_tool_fn = call_tool_fn
        self.allowed_prefixes = allowed_prefixes
        self._catalog: dict[str, DigitalToolDescriptor] = {}

    def _assert_allowed_env(self) -> None:
        if self.environment == "ple":
            raise DigitalBridgeDisabledInPLEError(
                "DigitalCapabilityBridge is disabled in PLE evaluation mode; "
                "use official evaluator tools and offline bundled capabilities only."
            )

    def _is_digital_tool(self, name: str) -> bool:
        return any(name.startswith(prefix) for prefix in self.allowed_prefixes)

    async def discover(self) -> list[DigitalToolDescriptor]:
        """Discover digital capabilities exposed by an attached Megas Digital MCP endpoint."""
        self._assert_allowed_env()
        if self._list_tools_fn is None:
            return []
        raw_tools = await self._list_tools_fn()
        discovered: dict[str, DigitalToolDescriptor] = {}
        for item in raw_tools:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            if not name or not self._is_digital_tool(name):
                continue
            schema = item.get("inputSchema")
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}
            discovered[name] = DigitalToolDescriptor(
                name=name,
                description=str(item.get("description") or "")[:1024],
                input_schema=schema,
            )
        self._catalog = discovered
        return list(discovered.values())

    def tool_names(self) -> list[str]:
        return sorted(self._catalog)

    async def invoke(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Validate args with reused Megas Digital validator and invoke via caller interface."""
        self._assert_allowed_env()
        if self._call_tool_fn is None:
            raise RuntimeError("No Megas Moves Digital MCP caller attached.")
        if tool_name not in self._catalog:
            raise KeyError(f"Digital tool not discovered or not permitted: {tool_name!r}")
        desc = self._catalog[tool_name]
        # Directly reuses verbatim `megasmoves/worker/megas/mcp/validation.py`.
        validate_tool_arguments(desc.name, desc.input_schema, arguments)
        return await self._call_tool_fn(desc.name, arguments)
