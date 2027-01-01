# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Offline boundary cases for declared outputs, using only a scripted provider."""

import json

import pytest

from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.models.provider import ModelReply
from megas.runtime.engine import MegasPhysicalRuntime


def batch(*calls):
    return ModelReply(
        calls={
            n: {
                "id": str(n),
                "name": name,
                "arguments": json.dumps(args),
                "extra": {},
                "function_extra": {},
            }
            for n, (name, args) in enumerate(calls)
        },
        finish="tool_calls",
    )


def plan(*paths):
    return "plan_update", {
        "node_id": "execute",
        "action": "outputs",
        "expected_outputs": paths,
    }


def save(path):
    return "write_file", {"path": path, "content": "result\n42\n"}


class Stub:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.choices = []

    def compact_messages(self, messages):
        pass

    async def complete(self, messages, tools, *, tool_choice, **kwargs):
        self.choices.append(tool_choice)
        answer = next(self.replies)
        if isinstance(answer, str) or tool_choice == "none":
            return ModelReply(
                text=answer if isinstance(answer, str) else "PASS", finish="stop"
            )
        return answer


def runtime(root, limit, *replies):
    return MegasPhysicalRuntime(
        LocalWorkspaceAdapter(root, timeout_sec=3600),
        Stub(*replies),
        environment_name="local_workspace",
        max_replies=limit,
        max_repair_rounds=0,
    )


@pytest.mark.asyncio
async def test_last_permitted_turn_can_fill_missing_declared_output(tmp_path):
    path = "result.csv"
    run = runtime(tmp_path, 2, batch(plan(path)), batch(save(path)))
    await run.solve("Calculate and save the result.")
    assert run.provider.choices == ["auto", "auto"]
    assert (tmp_path / path).read_text() == "result\n42\n"
    assert run.replies_used == 2
    assert run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_early_text_only_stop_has_one_chance_to_save_remainder(tmp_path):
    first, second = "one.csv", "two.csv"
    run = runtime(
        tmp_path,
        3,
        batch(plan(first, second), save(first)),
        "Complete",
        batch(save(second)),
    )
    await run.solve("Write the two requested reports.")
    assert run.replies_used == 3
    assert (tmp_path / first).read_text() == (tmp_path / second).read_text()
    assert run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_missing_evidence_cannot_be_padded_or_endlessly_retried(tmp_path):
    run = runtime(tmp_path, 9, batch(plan("missing.csv")), "PASS", "PASS")
    result = await run.solve("Only write if sufficient evidence is available.")
    assert run.replies_used == 3
    assert not list(tmp_path.iterdir())
    assert "failed" in result
    assert run.verifier.overall_status() == "failed"


@pytest.mark.asyncio
async def test_complete_outputs_keep_summary_turn(tmp_path):
    run = runtime(tmp_path, 2, batch(plan("one.csv"), save("one.csv")), "Summary")
    assert await run.solve("Write one result.") == "Summary"
    assert run.provider.choices == ["auto", "none"]


@pytest.mark.asyncio
async def test_text_only_request_finishes_without_nudge(tmp_path):
    run = runtime(tmp_path, 5, "Brief explanation")
    assert await run.solve("Give an explanation.") == "Brief explanation"
    assert run.replies_used == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_readonly_last_turn_stays_closed(tmp_path):
    run = runtime(tmp_path, 1, batch(save("one.csv")))
    run._direct_mode = True
    run.tools.artifact_requirements["one.csv"] = ()
    messages = [{"role": "user", "content": "Review"}]
    await run._run_role_loop(
        "execution_specialist", messages, wrap_up_at_remaining=45, read_only=True
    )
    assert run.provider.choices == ["none"]
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_deadline_stays_closed_even_with_pending_outputs(tmp_path):
    run = runtime(tmp_path, 3, batch(save("missing.csv")))
    run._direct_mode = True
    run.tools.artifact_requirements["missing.csv"] = ()
    run.adapter.time_left = lambda: 48
    messages = [{"role": "user", "content": "Write"}]
    await run._run_role_loop(
        "execution_specialist", messages, wrap_up_at_remaining=45, read_only=False
    )
    assert run.provider.choices == ["none"]
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_full_local_budget_still_reserves_independent_review(tmp_path):
    class Provider:
        local_bridge = True

        def __init__(self):
            self.calls = 0
            self.reviews = 0

        def compact_messages(self, messages):
            pass

        async def complete(
            self, messages, tools, *, charge_request, tool_choice, **kwargs
        ):
            another = charge_request()
            self.calls += 1
            role = messages[0]["content"]
            if "Execution Specialist" in role:
                if tool_choice == "none":
                    return ModelReply(text="Summary", finish="stop")
                if not any(m["role"] == "tool" for m in messages):
                    return batch(plan("result.csv"))
                if not another:
                    return batch(save("result.csv"))
                return batch(("context_query", {"query": f"reading{self.calls}"}))
            if "Verification Engineer" in role:
                self.reviews += 1
                assert (tmp_path / "result.csv").is_file()
                return ModelReply(text="PASS", finish="stop")
            return ModelReply(text="Summary", finish="stop")

    provider = Provider()
    run = MegasPhysicalRuntime(
        LocalWorkspaceAdapter(tmp_path, timeout_sec=3600),
        provider,
        environment_name="local_workspace",
        max_repair_rounds=0,
    )
    await run.solve("Write a single report and verify the recorded result.")
    assert 40 <= provider.calls == run.replies_used <= 60
    assert provider.reviews == 1
    assert run.verifier.overall_status() == "passed"
