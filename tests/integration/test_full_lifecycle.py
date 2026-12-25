from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.models.provider import ModelReply
from megas.runtime.engine import MegasPhysicalRuntime


class ScriptedProvider:
    """Deterministic mock ModelProvider driving full 14-step lifecycle including repair loop."""

    def __init__(self) -> None:
        self.model_name = "gemini-helium"
        self.step = 0

    def compact_messages(self, messages: list[dict[str, Any]], **_kwargs: Any) -> bool:
        return False

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **_kwargs: Any) -> ModelReply:
        self.step += 1
        sys_msg = messages[0]["content"]
        # Analyst
        if "Project Analyst" in sys_msg:
            return ModelReply(text="Deliverable: /report.json; Constraint: energy balance closes.", finish="stop")
        # Chief Engineer
        if "Chief Engineer" in sys_msg:
            if not any(m.get("role") == "tool" for m in messages):
                return ModelReply(
                    calls={0: {"id": "c1", "name": "matterpkg_resolve", "arguments": json.dumps({"packages": ["mechanical-eng"]}), "extra": {}, "function_extra": {}}},
                    finish="tool_calls",
                )
            return ModelReply(text="Plan: run cooling_plant_sizing, write report.json, verify.", finish="stop")
        # Execution Specialist (deliberately writes invalid JSON first, then repairs!)
        if "Discipline & Execution Specialist" in sys_msg:
            is_repair = any("reported gaps" in str(m.get("content", "")) for m in messages)
            if not is_repair:
                tool_count = sum(1 for m in messages if m.get("role") == "tool")
                if tool_count == 0:
                    return ModelReply(
                        calls={0: {"id": "c2", "name": "matterpkg_run", "arguments": json.dumps({"package": "mechanical-eng", "operation": "cooling_plant_sizing", "payload": {"it_load_kw": 2000.0, "chiller_cop": 5.0}}), "extra": {}, "function_extra": {}}},
                        finish="tool_calls",
                    )
                if tool_count == 1:
                    return ModelReply(
                        calls={0: {"id": "c3", "name": "write_file", "arguments": json.dumps({"path": "report.json", "content": "{BROKEN_JSON"}), "extra": {}, "function_extra": {}}},
                        finish="tool_calls",
                    )
                return ModelReply(text="Wrote report.json with sizing results.", finish="stop")
            else:
                if not any(m.get("role") == "tool" and "repaired" in str(m.get("content", "")) for m in messages):
                    if messages[-1].get("role") == "user":
                        return ModelReply(
                            calls={0: {"id": "c4", "name": "write_file", "arguments": json.dumps({"path": "report.json", "content": json.dumps({"status": "repaired", "it_load_kw": 2000.0})}), "extra": {}, "function_extra": {}}},
                            finish="tool_calls",
                        )
                return ModelReply(text="Repaired report.json; verified valid JSON.", finish="stop")
        # Independent Verification Engineer
        if "Independent Verification Engineer" in sys_msg:
            if '"overall_status": "failed"' in messages[1]["content"]:
                return ModelReply(text="1. report.json fails JSON parsing; fix formatting.", finish="stop")
            return ModelReply(text="PASS", finish="stop")
        # Final Reviewer
        return ModelReply(text="Final verified deliverable: report.json (2000 kW plant). Requires qualified review.", finish="stop")


@pytest.mark.asyncio
async def test_full_lifecycle_detects_broken_artifact_and_repairs(tmp_path: Path) -> None:
    adapter = LocalWorkspaceAdapter(tmp_path, timeout_sec=3600)
    provider = ScriptedProvider()
    ckpt = tmp_path / "mission.ckpt.json"
    runtime = MegasPhysicalRuntime(adapter, provider, checkpoint_path=ckpt, environment_name="local_workspace")
    final = await runtime.solve("Size a 2 MW cooling plant and emit report.json.")
    assert "report.json" in final
    parsed = json.loads((tmp_path / "report.json").read_text())
    assert parsed["status"] == "repaired"
    assert runtime.verifier.overall_status() == "passed"
    assert "repair_round_1" in runtime.stage_history
    assert ckpt.exists()
