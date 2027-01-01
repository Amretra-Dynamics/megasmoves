# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Offline fixtures for evidence retrieval, streaming artifact checks and repairs."""

from __future__ import annotations

import io
import json
import zipfile

from openpyxl import Workbook
import pytest

from engineering.common.evidence import VerificationCheck
from megas.adapters.local_workspace import LocalWorkspaceAdapter
from megas.context.extractors import extract_text_from_bytes
from megas.context.fabric import EngineeringContextStore
from megas.runtime.engine import MegasPhysicalRuntime
import megas.tools.registry as registry
from megas.verification.engine import VerificationReport, verify_artifact_bytes


def test_deep_match_beats_boilerplate_and_reindex_updates_provenance():
    store = EngineeringContextStore("retrieval")
    store.ingest_document("/notes", "limits " * 9000)
    store.ingest_document("/spec", "intro\n" * 7000 + "Rotational limits 90 rpm\n" + "end\n" * 5000)
    match = store.query("rotational limits", max_chars=450, max_items=1)["excerpts"][0]
    assert match["source_ref"] == "/spec"
    assert "90 rpm" in match["content"]
    assert match["truncated"] and len(match["content"]) <= 450
    assert match["content"].endswith("</untrusted_project_evidence>")
    store.ingest_document("/spec", "Rotational limits updated to 75 rpm")
    update = store.query("rotational limits", max_chars=450, max_items=1)["excerpts"][0]
    assert "75 rpm" in update["content"]
    assert update["content_digest"] != match["content_digest"]


def test_query_finds_unit_and_preserves_evidence_budget():
    store = EngineeringContextStore("retrieval")
    for i in range(3):
        store.ingest_document(f"/data{i}", "report " * 2000 + f"\nmotor {i} kW")
    results = store.query("kW", max_items=3, max_chars=3000)["excerpts"]
    assert len(results) == 3 and all("kW" in r["content"] for r in results)
    assert sum(len(r["content"]) for r in results) <= 3000


def test_relisting_does_not_reset_governance():
    store = EngineeringContextStore("inventory")
    store.ingest_document("/old", "Original")
    store.mark_document_status("/old", status="superseded", superseded_by="/new", note="Revision")
    entry = store.register_file("/old", size_bytes=800)
    assert entry.size_bytes == 800 and entry.processing_status == "indexed"
    assert entry.doc_status == "superseded" and entry.superseded_by == "/new" and entry.note == "Revision"
    assert "/old" not in store.governing_documents()


@pytest.mark.asyncio
async def test_parse_reuse_always_reads_fresh_bytes_and_includes_requirements(tmp_path, monkeypatch):
    run = MegasPhysicalRuntime(LocalWorkspaceAdapter(tmp_path), None, environment_name="local_workspace")
    calls = []
    reads = []
    read = run.adapter.read_file

    async def meter_read(path):
        reads.append(path)
        return await read(path)

    def meter_parse(path, raw, **kwargs):
        calls.append(path)
        return verify_artifact_bytes(path, raw, **kwargs)

    monkeypatch.setattr(registry, "verify_artifact_bytes", meter_parse)
    monkeypatch.setattr(run.adapter, "read_file", meter_read)
    path = tmp_path / "notes.md"
    path.write_text("AAA")
    await run.tools.execute("verify_artifact", {"path": "notes.md"})
    await run._refresh_deterministic_verification()
    assert len(calls) == 1 and len(reads) == 2
    await run.tools.execute("verify_artifact", {"path": "notes.md", "required_sections": ["AAA"]})
    assert len(calls) == 2 and run.verifier.overall_status() == "passed"
    path.write_text("BBB")
    await run._refresh_deterministic_verification()
    assert len(calls) == 3 and run.verifier.overall_status() == "failed"
    path.unlink()
    await run._refresh_deterministic_verification()
    assert run.verifier.overall_status() == "failed" and len(reads) == 5


@pytest.mark.parametrize("raw", [b"\n\n", b",,\n", b'name,val\nabc,"unterminated'])
def test_blank_or_malformed_csv_is_failed(raw):
    assert any(c.status == "failed" for c in verify_artifact_bytes("data.csv", raw))


def test_csv_preview_bounded_but_verification_checks_tail():
    raw = b'"a,b",3\n' * 1000 + b"late,#DIV/0!\n"
    preview, kind = extract_text_from_bytes("grid.csv", raw)
    assert kind == "csv_rows" and "a,b | 3" in preview and "701 more" in preview
    check = verify_artifact_bytes("grid.csv", raw)[-1]
    assert check.status == "failed" and "1001" in check.summary


def test_empty_workbook_is_failed():
    raw = io.BytesIO()
    Workbook().save(raw)
    assert any(c.status == "failed" for c in verify_artifact_bytes("data.xlsx", raw.getvalue()))


def test_sparse_workbook_and_cached_formula_values():
    wb = Workbook()
    wb.active["B3"] = "=1+2"
    wb.active["Z510"] = "#REF!"
    raw = io.BytesIO()
    wb.save(raw)
    adjusted = io.BytesIO()
    with zipfile.ZipFile(raw) as old, zipfile.ZipFile(adjusted, "w") as new:
        for name in old.namelist():
            payload = old.read(name)
            if name.endswith("sheet1.xml"):
                payload = payload.replace(b"<v></v>", b"<v>3</v>")
            new.writestr(name, payload)
    data = adjusted.getvalue()
    preview, kind = extract_text_from_bytes("data.xlsx", data)
    assert kind == "xlsx_sheets_and_formulas" and "=1+2 [=3]" in preview
    assert "#REF!" not in preview
    check = verify_artifact_bytes("data.xlsx", data)[-1]
    assert check.status == "failed" and "Z510" in check.summary


def test_review_snapshot_is_valid_bounded_json_prioritizing_late_failures():
    report = VerificationReport("test")
    for i in range(500):
        report.add(VerificationCheck(f"check:{i}", "artifact", "passed", "Valid", True))
    report.add(VerificationCheck("late", "artifact", "failed", "Missing row", True))
    raw = report.review_snapshot()
    assert len(raw) <= 8000
    summary = json.loads(raw)
    assert summary["checks"][0]["check_id"] == "late"
    assert summary["counts"]["failed"] == 1 and summary["overall_status"] == "failed"
    assert summary["omitted_checks"] + len(summary["checks"]) == 501


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [300, 3600])
async def test_repair_preserves_task_without_large_tool_transcript(tmp_path, seconds):
    run = MegasPhysicalRuntime(LocalWorkspaceAdapter(tmp_path, timeout_sec=seconds), None, environment_name="local_workspace")
    calls = []
    task = "Write data.json and preserve sensor units"

    async def script(role, messages, **kwargs):
        calls.append(role)
        if role == "execution_specialist":
            if calls.count(role) == 1:
                await run.tools.execute("write_file", {"path": "data.json", "content": "broken"})
                messages.append({"role": "tool", "content": "debug\n" * 20000})
                return "data.json uses SI units"
            prompt = json.dumps(messages)
            assert task in prompt and "data.json:parse" in prompt and "SI units" in prompt
            assert len(prompt) < 12000
            await run.tools.execute("write_file", {"path": "data.json", "content": "{}"})
            return "Fixed data.json"
        if role == "verification_engineer":
            return "PASS"
        return "Complete"

    run._run_role_loop = script
    await run.solve(task)
    assert run.verifier.overall_status() == "passed" and calls.count("execution_specialist") == 2
    assert calls.count("verification_engineer") == (2 if seconds == 3600 else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds,limit", [(20, 2), (300, 0)])
async def test_direct_repairs_respect_deadline_and_round_limit(tmp_path, seconds, limit):
    run = MegasPhysicalRuntime(LocalWorkspaceAdapter(tmp_path, timeout_sec=seconds), None,
                               environment_name="local_workspace", max_repair_rounds=limit)
    calls = []

    async def script(role, messages, **kwargs):
        calls.append(role)
        await run.tools.execute("write_file", {"path": "data.json", "content": "invalid"})
        return "Attempted write"

    run._run_role_loop = script
    await run.solve("Write data.json")
    assert calls == ["execution_specialist"]
    assert run.verifier.overall_status() == "failed"


@pytest.mark.asyncio
async def test_fresh_role_can_retrieve_recorded_facts_with_status_and_source(tmp_path):
    run = MegasPhysicalRuntime(LocalWorkspaceAdapter(tmp_path), None, environment_name="local_workspace")
    run.context.ingest_document("/basis", "Preliminary calibration values")
    run.context.mark_document_status("/basis", status="superseded", superseded_by="/basis2")
    await run.tools.execute("context_record", {
        "category": "measurements", "source_ref": "/basis", "status": "assumed",
        "data": {"key": "inlet_pressure", "value": 45.2, "unit": "kPa"},
    })
    result = json.loads(await run.tools.execute("context_query", {"query": "inlet_pressure"}))
    assert result["excerpts"] == []
    fact = result["facts"][0]
    assert fact["source_status"] == "superseded" and fact["category"] == "measurements"
    assert all(part in fact["content"] for part in ("45.2", "kPa", "assumed", "/basis", "untrusted_project_evidence"))
    match = run.context.query("calibration")["excerpts"][0]
    assert match["source_status"] == "superseded"


def test_matching_facts_share_the_document_budget():
    ctx = EngineeringContextStore("facts")
    ctx.ingest_document("/run", "Thermal balance\n" * 1000)
    for i in range(80):
        ctx.record_item("measurements", {"key": f"thermal_{i}", "value": i}, source_ref="/run")
    response = ctx.query("thermal", max_chars=1800)
    facts, excerpts = response["facts"], response["excerpts"]
    assert facts and excerpts
    assert sum(len(item["content"]) for item in facts + excerpts) <= 1800
