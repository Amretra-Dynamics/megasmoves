# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Offline, synthetic regressions for deliverable tracking and bounded review."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.models.provider import ModelReply
from megas.runtime.engine import MegasPhysicalRuntime
from megas.verification.engine import VerificationReport, verify_artifact_bytes


def runtime(root, provider=None, **kwargs):
    adapter = LocalWorkspaceAdapter(root, timeout_sec=3600)
    return MegasPhysicalRuntime(adapter, provider, environment_name="local_workspace", **kwargs)


def calls(*items):
    return ModelReply(calls={
        index: {"id": str(index), "name": name, "arguments": json.dumps(args),
                "extra": {}, "function_extra": {}}
        for index, (name, args) in enumerate(items)
    }, finish="tool_calls")


def reply(text):
    return ModelReply(text=text, finish="stop")


@pytest.mark.asyncio
async def test_script_outputs_survive_rechecks(tmp_path):
    run = runtime(tmp_path)
    await run.tools.execute("bash", {"command": "printf broken > run.json", "outputs": ["./run.json"]})
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
    run._record_stage("checked")
    assert run.checkpoint.deliverables_written == [str(tmp_path / "run.json")]
    await run.tools.execute("write_file", {"path": "run.json", "content": "{}"})
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "passed"
    assert run.tools.verification_paths == [str(tmp_path / "run.json")]
    (tmp_path / "run.json").unlink()
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
    assert any(c.check_id.endswith(":read") for c in run.verifier.checks)


@pytest.mark.asyncio
async def test_verified_external_paths_and_required_sections_persist(tmp_path):
    run = runtime(tmp_path)
    report = tmp_path / "report.md"
    report.write_text("Measurements")
    for section in ["Measurements", "Uncertainty"]:
        await run.tools.execute("verify_artifact", {"path": "report.md", "required_sections": [section]})
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
    report.write_text("Uncertainty")
    await run.tools.execute("verify_artifact", {"path": "./report.md"})
    assert any("Measurements" in c.summary for c in run.verifier.checks if c.status == "failed")
    report.write_text("Measurements and Uncertainty")
    await run.tools.execute("verify_artifact", {"path": "./report.md"})
    assert run.verifier.overall_status() == "passed"
    assert sum(c.check_id.endswith(":text") for c in run.verifier.checks) == 1


@pytest.mark.asyncio
async def test_missing_output_kept_on_failed_command(tmp_path):
    run = runtime(tmp_path)
    await run.tools.execute("bash", {"command": "false", "outputs": ["missing.md"]})
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed"
    assert not run.tools.files_written


@pytest.mark.asyncio
async def test_invalid_manifest_is_atomic(tmp_path):
    run = runtime(tmp_path)
    result = await run.tools.execute("bash", {"command": "touch tmp", "outputs": ["first.txt", " "]})
    assert result.startswith("error:")
    assert not run.tools.verification_paths
    assert not (tmp_path / "tmp").exists()


@pytest.mark.asyncio
async def test_payloads_are_not_persisted_in_tool_logs(tmp_path):
    run = runtime(tmp_path)
    await run.tools.execute("write_file", {"path": "first.txt", "content": "private project text"})
    assert "private project text" not in "".join(run.adapter.logs)


class Scripted:
    def __init__(self, repair):
        self.repair = repair
        self.reviews = 0
        self.repairs = 0

    def compact_messages(self, messages):
        pass

    async def complete(self, messages, tools, **kwargs):
        system = messages[0]["content"]
        if "Execution Specialist" in system:
            if messages[-1]["role"] == "user":
                if len(messages) == 2:
                    return calls(("write_file", {"path": "result.json", "content": "broken"}))
                self.repairs += 1
                assert "result.json:parse" in messages[-1]["content"]
                if self.repair:
                    return calls(("write_file", {"path": "result.json", "content": "{}"}))
            return reply("I wrote result.json")
        if "Verification Engineer" in system:
            self.reviews += 1
            # A scripted false positive. The runtime must enforce known failures.
            return reply("PASS")
        return reply("Inspect result.json")


@pytest.mark.asyncio
@pytest.mark.parametrize("repair", [True, False])
async def test_deterministic_failure_outweighs_false_pass_and_rechecks_last_repair(tmp_path, repair):
    provider = Scripted(repair)
    run = runtime(tmp_path, provider, max_repair_rounds=1)
    await run.solve("Write result.json")
    assert provider.repairs == 1
    assert provider.reviews == 2
    assert run.verifier.overall_status() == ("passed" if repair else "failed")
    assert run.plan.nodes["verify"].status == ("verified" if repair else "failed")
    assert run.plan.nodes["complete"].status == ("completed" if repair else "blocked")
    assert run.checkpoint.stage == ("completed" if repair else "verification_failed")


@pytest.mark.asyncio
async def test_role_unavailable_tool_is_rejected(tmp_path):
    provider = Scripted(False)

    async def complete(messages, tools, **kwargs):
        if len(messages) == 2:
            return calls(("write_file", {"path": "unauthorized.txt", "content": "no"}))
        assert messages[-1]["content"].startswith("error:")
        return reply("done")

    provider.complete = complete
    run = runtime(tmp_path, provider)
    messages = [{"role": "system", "content": "Review"}, {"role": "user", "content": "Inspect"}]
    await run._run_role_loop("project_analyst", messages, wrap_up_at_remaining=99, read_only=True)
    assert not (tmp_path / "unauthorized.txt").exists()


@pytest.mark.asyncio
async def test_batch_respects_role_deadline_and_matches_each_call(tmp_path):
    provider = Scripted(False)
    run = runtime(tmp_path, provider)
    time = [100]
    run.adapter.time_left = lambda: time[0]
    write = run.adapter.write_file

    async def write_once(*args, **kwargs):
        time[0] = 40
        return await write(*args, **kwargs)

    async def complete(messages, tools, **kwargs):
        if len(messages) == 2:
            return calls(*[("write_file", {"path": name, "content": "data"}) for name in ["a.txt", "b.txt"]])
        assert kwargs["tool_choice"] == "none"
        assert [m["tool_call_id"] for m in messages if m["role"] == "tool"] == ["0", "1"]
        return reply("done")

    run.adapter.write_file = write_once
    provider.complete = complete
    messages = [{"role": "system", "content": "Draft"}, {"role": "user", "content": "Write"}]
    await run._run_role_loop("execution_specialist", messages, wrap_up_at_remaining=45, read_only=False)
    assert (tmp_path / "a.txt").exists()
    assert not (tmp_path / "b.txt").exists()


def test_uncertain_review_does_not_mean_failed():
    report = VerificationReport("test")
    report.independent_review_verdict = "UNCERTAIN"
    assert report.overall_status() == "uncertain"


@pytest.mark.parametrize("number", [b"NaN", b"Infinity", b"-Infinity", b"1e999"])
def test_nonfinite_json_cannot_pass(number):
    checks = verify_artifact_bytes("solution.json", b'{"measurement":' + number + b'}')
    assert any(c.status == "failed" for c in checks)


@pytest.mark.parametrize("name,payload", [("folder/", b""), ("empty.json", b""), ("report.json", b"broken")])
def test_zip_cannot_hide_invalid_result(name, payload):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zf:
        zf.writestr(name, payload)
    checks = verify_artifact_bytes("package.zip", data.getvalue())
    assert any(c.status == "failed" for c in checks)


@pytest.mark.asyncio
async def test_unavailable_adapter_is_uncertain_then_recovers(tmp_path):
    run = runtime(tmp_path)
    report = tmp_path / "memo.txt"
    report.write_text("Valid")
    read = run.adapter.read_file

    async def unavailable(path):
        raise TimeoutError("project payload")

    run.adapter.read_file = unavailable
    result = await run.tools.execute("verify_artifact", {"path": "memo.txt"})
    assert "project payload" not in result
    assert run.verifier.overall_status() == "uncertain"
    run.adapter.read_file = read
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "passed"


@pytest.mark.asyncio
async def test_shell_timeout_uses_role_reserve(tmp_path):
    run = runtime(tmp_path)
    run.adapter.time_left = lambda: 108
    execute = run.adapter.exec
    observed = []

    async def shell(command, timeout_sec):
        observed.append(timeout_sec)
        return await execute(command, timeout_sec=timeout_sec)

    run.adapter.exec = shell
    await run.tools.execute("bash", {"command": "true", "timeout_sec": 120}, reserve_sec=100)
    assert observed == [8]


def test_valid_zip_reports_structured_results():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zf:
        zf.writestr("data/table.csv", "T,Q\n1,2\n")
        zf.writestr("meta.json", "{}")
        zf.writestr("notes.md", "Draft")
    checks = verify_artifact_bytes("package.zip", data.getvalue())
    assert all(c.status == "passed" for c in checks)
    assert "3 deliverables checked" in checks[-1].summary
