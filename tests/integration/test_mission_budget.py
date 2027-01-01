# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Synthetic multi-output acceptance, budget and loop regressions. No live model."""

from __future__ import annotations

import json

import pytest

from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.models.provider import ModelReply
from megas.runtime.engine import MegasPhysicalRuntime


def runtime(root, agent=None, **kwargs):
    return MegasPhysicalRuntime(
        LocalWorkspaceAdapter(root, timeout_sec=3600), agent, environment_name="local_workspace", **kwargs
    )


def calls(*items):
    return ModelReply(calls={
        index: {"id": str(index), "name": name, "arguments": json.dumps(args),
                "extra": {}, "function_extra": {}}
        for index, (name, args) in enumerate(items)
    }, finish="tool_calls")


def reply(text="Complete"):
    return ModelReply(text=text, finish="stop")


def write(path, text):
    return "write_file", {"path": path, "content": text}


def inspect_output():
    return "verify_artifact", {
        "path": "data.json",
        "numeric_bounds": [{"pointer": "/samples/0", "minimum": 2, "maximum": 5},
                           {"pointer": "/samples/1", "minimum": 0, "maximum": 1}],
    }


class SyntheticAgent:
    """Write an incomplete first draft, then repeat a harmless read until redirected."""
    def __init__(self):
        self.replies = 0
        self.reviews = 0
        self.repairs = 0
        self.budget_notes = []
        self.warned = False

    def compact_messages(self, messages):
        pass

    async def complete(self, messages, tools, *, tool_choice, **kwargs):
        self.replies += 1
        role = messages[0]["content"]
        prior = sum(m["role"] == "tool" for m in messages)
        if "Chief Engineer" in role and not prior and tool_choice == "auto":
            return calls(("plan_update", {
                "action": "add", "node_id": "pack", "objective": "Package all deliverables",
                "expected_outputs": ["data.json", "notes.md", "trend.csv"],
            }))
        if "Verification Engineer" in role:
            self.reviews += 1
            return reply("PASS")
        if "Execution Specialist" not in role:
            return reply()
        last = messages[-1]["content"]
        if "reported gaps" in last:
            self.repairs += 1
            assert "data.json" in last and "notes.md" in last and "trend.csv" in last
            return calls(write("data.json", '{"samples":[4,1]}'), write("notes.md", "Results"),
                         write("trend.csv", "x,y\n1,2\n"))
        if tool_choice == "none" or self.repairs:
            return reply("Completed draft")
        if prior == 0:
            return calls(write("data.json", '{"samples":[8,-2]}'), inspect_output())
        self.budget_notes.append(last)
        self.warned |= "Loop guard" in last
        return calls(("read_file", {"path": "data.json"}))


@pytest.mark.asyncio
async def test_incomplete_three_output_draft_is_repaired_inside_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("MEGAS_MAX_REPLIES", "24")
    agent = SyntheticAgent()
    run = runtime(tmp_path, agent, max_turns_per_step=60)
    await run.solve("Make data.json, notes.md and trend.csv with valid samples")
    print("synthetic mission", agent.replies, "replies", len(run.tools.files_written), "written",
          agent.reviews, "reviews", agent.repairs, "repairs", run.verifier.overall_status())
    assert agent.replies <= 24 and agent.warned
    assert agent.repairs == 1 and agent.reviews == 2
    assert any("notes.md" in text and "replies" in text for text in agent.budget_notes)
    assert {item.name for item in tmp_path.iterdir()} == {"data.json", "notes.md", "trend.csv"}
    assert json.loads((tmp_path / "data.json").read_text())["samples"] == [4, 1]
    assert run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_planned_outputs_checked_before_first_write_and_never_erased(tmp_path):
    run = runtime(tmp_path)
    run._init_lifecycle_graph("Two outputs")
    await run.tools.execute("plan_update", {"action": "outputs", "node_id": "execute",
                                             "expected_outputs": ["report.md", "./data.json"]})
    await run.tools.execute("plan_update", {"action": "outputs", "node_id": "execute",
                                             "expected_outputs": ["data.json"]})
    await run.tools.execute(*write("data.json", "{}"))
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
    assert any("report.md" in c.check_id for c in run.verifier.checks if c.status == "failed")
    assert len(run.plan.nodes["execute"].expected_outputs) == 2
    assert len(run.tools.verification_paths) == 2
    await run.tools.execute(*write("report.md", "Results"))
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_missing_and_invalid_constraints_survive_partial_repair(tmp_path):
    run = runtime(tmp_path)
    await run.tools.execute(*write("data.json", '{"samples":[8,-2]}'))
    await run.tools.execute(*inspect_output())
    await run.tools.execute("verify_artifact", {"path": "notes.md", "required_sections": ["Balance"]})
    await run._refresh_deterministic_verification()
    assert run.verifier.counts()["failed"] == 3
    await run.tools.execute(*write("data.json", '{"samples":[2,-2]}'))
    await run.tools.execute(*write("notes.md", "Balance"))
    await run._refresh_deterministic_verification()
    assert run.verifier.counts()["failed"] == 1
    await run.tools.execute(*write("data.json", '{"samples":[5,0]}'))
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "passed"
    await run.tools.execute("verify_artifact", {"path": "data.json", "numeric_bounds": [
        {"pointer": "/samples/0", "maximum": 4}
    ]})
    assert run.verifier.overall_status() == "failed"
    await run.tools.execute(*write("data.json", '{"samples":[1,0]}'))
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["true", '"4"', "null", "{}", "[]"])
async def test_missing_or_nonnumeric_values_cannot_pass(tmp_path, value):
    run = runtime(tmp_path)
    await run.tools.execute(*write("data.json", '{"samples":[' + value + ']}'))
    await run.tools.execute(*inspect_output())
    assert run.verifier.counts()["failed"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("bounds", [
    [{"pointer": "/x"}], [{"pointer": "/x", "minimum": True}],
    [{"pointer": "/x", "minimum": 3, "maximum": 2}], [{"pointer": "x", "maximum": 7}],
])
async def test_invalid_acceptance_declaration_is_atomic(tmp_path, bounds):
    run = runtime(tmp_path)
    message = await run.tools.execute("verify_artifact", {"path": "missing.json", "numeric_bounds": bounds})
    assert message.startswith("error:") and not run.tools.verification_paths


class BusyAgent:
    def __init__(self, same):
        self.replies = 0
        self.wraps = 0
        self.same = same

    def compact_messages(self, messages):
        pass

    async def complete(self, messages, tools, *, tool_choice, **kwargs):
        self.replies += 1
        if tool_choice == "none":
            self.wraps += 1
            return reply("PASS" if "Verification Engineer" in messages[0]["content"] else "Summary")
        return calls(("context_query", {"query": "same" if self.same else f"step{self.replies}"}))


@pytest.mark.asyncio
@pytest.mark.parametrize("quota", [8, 17, 24, 43])
async def test_global_bound_applies_across_busy_roles(tmp_path, monkeypatch, quota):
    monkeypatch.setenv("MEGAS_MAX_REPLIES", str(quota))
    agent = BusyAgent(same=False)
    run = runtime(tmp_path, agent, max_turns_per_step=30)
    await run.solve("Review the engineering brief")
    assert 1 <= agent.replies <= quota
    assert agent.wraps >= 1
    assert agent.replies == run.replies_used


@pytest.mark.asyncio
async def test_repeated_observation_yields_early_but_changing_results_continue(tmp_path):
    agent = BusyAgent(same=True)
    run = runtime(tmp_path, agent, max_turns_per_step=14)

    async def exercise():
        return await run._run_role_loop(
            "execution_specialist", [{"role": "system", "content": "Execute"}, {"role": "user", "content": "Task"}],
            wrap_up_at_remaining=80, read_only=False,
        )

    result = await exercise()
    print("unchanged", agent.replies, "replies", agent.wraps, "wraps")
    assert result == "Summary" and agent.replies <= 6
    agent.replies = 0

    async def changing(*args, **kwargs):
        return f"next reading {agent.replies}"

    run.tools.execute = changing
    assert await exercise() == "Summary" and agent.replies == 14


@pytest.mark.asyncio
async def test_missing_output_prevents_bare_pass_at_cutoff(tmp_path):
    run = runtime(tmp_path, max_replies=3, max_repair_rounds=0)
    run.adapter.final_message = None

    async def script(role, messages, **kwargs):
        await run.tools.execute("plan_update", {"action": "outputs", "node_id": "execute",
                                                "expected_outputs": ["table.csv", "missing.txt"]})
        await run.tools.execute(*write("table.csv", "value\n1\n"))
        return "PASS"

    run._run_role_loop = script
    result = await run.solve("Two final files")
    assert run.plan.nodes["complete"].status == "blocked"
    assert result == run.adapter.final_message and "missing.txt" in result and "failed" in result


@pytest.mark.asyncio
async def test_one_reply_allows_final_writes_and_returns_confirmed_paths(tmp_path):
    agent = BusyAgent(same=False)

    async def once(messages, tools, *, tool_choice, **kwargs):
        assert tool_choice == "auto"
        return calls(write("first.json", "{}"), write("second.md", "Complete"))

    agent.complete = once
    run = runtime(tmp_path, agent, max_replies=1)
    summary = await run.solve("Emit two files")
    assert "first.json" in summary and "second.md" in summary
    assert run.replies_used == 1 and run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_pointer_escapes_and_exact_inclusive_range(tmp_path):
    run = runtime(tmp_path)
    await run.tools.execute(*write("samples.json", '{"a/b":{"x~y":[3.5]}}'))
    await run.tools.execute("verify_artifact", {"path": "samples.json", "numeric_bounds": [
        {"pointer": "/a~1b/x~0y/0", "minimum": 3.5, "maximum": 3.5}
    ]})
    assert run.verifier.overall_status() == "passed"
    await run.tools.execute(*write("samples.json", '{"a/b":{"x~y":[3.5001]}}'))
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
