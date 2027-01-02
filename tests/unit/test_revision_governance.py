# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Tests for document revision governance and citation-register precision auditing."""

from __future__ import annotations

from megas.context.fabric import EngineeringContextStore
from megas.verification.engine import verify_citation_register


def test_revision_governance_and_citation_register_precision() -> None:
    store = EngineeringContextStore("m-rev-test")
    store.ingest_document("project/criteria_2026.md", "Section 4.2: Maximum drift ratio is H/400.")
    store.mark_document_status("project/criteria_2026.md", status="governing", asset_scope="Building A")

    store.ingest_document("project/criteria_2024_old.md", "Section 4.2: Maximum drift ratio is H/300.")
    store.mark_document_status(
        "project/criteria_2024_old.md",
        status="superseded",
        superseded_by="project/criteria_2026.md",
        note="Replaced by 2026 revision",
    )

    store.ingest_document("project/building_b_wind.md", "Section 2.1: Wind speed 115 mph.")
    store.mark_document_status("project/building_b_wind.md", status="other_asset", asset_scope="Building B")

    assert store.governing_documents() == ["project/criteria_2026.md"]
    assert store.summary()["superseded_count"] == 1
    assert store.summary()["other_asset_count"] == 1

    # Valid register passes with precision 1.0
    ok = verify_citation_register(
        [{"document": "project/criteria_2026.md", "clause": "Section 4.2"}],
        store,
    )
    assert ok.status == "passed"
    assert ok.actual == 1.0

    # Mixed wrong register (superseded + other_asset + nonexistent clause) drops precision below 0.60 -> failed
    bad = verify_citation_register(
        [
            {"document": "project/criteria_2026.md", "clause": "Section 4.2"},
            {"document": "project/criteria_2024_old.md", "clause": "Section 4.2"},
            {"document": "project/building_b_wind.md", "clause": "Section 2.1"},
            {"document": "project/criteria_2026.md", "clause": "Section 9.9"},
        ],
        store,
    )
    assert bad.status == "failed"
    assert bad.actual == 0.25

    # Unindexed document text -> uncertain (never silently passed!)
    store.register_file("project/unparsed.pdf", processing_status="discovered")
    store.mark_document_status("project/unparsed.pdf", status="governing")
    unc = verify_citation_register(
        [{"document": "project/unparsed.pdf", "clause": "Section 1.0"}],
        store,
    )
    assert unc.status == "uncertain"


def test_select_context_diverse_multi_doc_budget() -> None:
    store = EngineeringContextStore("m-div-test")
    store.ingest_document("project/huge_criteria.md", "wind shear diaphragm " * 600)
    store.ingest_document("project/ahj_letter.md", "wind shear revision governing amendment")
    store.ingest_document("project/wind_study.md", "diaphragm roof shear velocity")
    res = store.query("wind shear diaphragm", max_items=3, max_chars=3600)
    refs = {e["source_ref"] for e in res["excerpts"]}
    assert len(refs) == 3
    assert "project/ahj_letter.md" in refs
    assert "project/wind_study.md" in refs


def test_context_dedup_o1_and_pdf_early_stop(monkeypatch) -> None:
    import sys
    import types
    from megas.context.extractors import extract_text_from_bytes

    store = EngineeringContextStore("m-dedup")
    stds_text = " ".join(f"ASTM A{i:03d}" for i in range(1, 151))
    store.ingest_document("spec_a.md", stds_text + " " + stds_text)
    assert len(store.indexes["standards_references"]) == 150
    assert len(store._index_canons["standards_references"]) == 150

    calls = 0

    class _FakePage:
        def __init__(self, idx: int) -> None:
            self._idx = idx

        def extract_text(self) -> str:
            nonlocal calls
            calls += 1
            return f"page {self._idx} " + ("x" * 200)

    class _FakeReader:
        def __init__(self, _bio) -> None:
            self.pages = [_FakePage(i) for i in range(1, 11)]

    fake_mod = types.ModuleType("pypdf")
    fake_mod.PdfReader = _FakeReader
    monkeypatch.setitem(sys.modules, "pypdf", fake_mod)

    text, kind = extract_text_from_bytes("big.pdf", b"%PDF-1.7", max_chars=500)
    assert kind == "pdf_text"
    assert calls < 10
    assert "more page(s) omitted past max_chars=500" in text


def test_load_citation_register_rows_csv_json_xlsx_and_missing_column() -> None:
    import io
    import json
    import openpyxl
    from megas.verification.engine import load_citation_register_rows

    rows_csv, err_csv = load_citation_register_rows(
        "register.csv", b"Source Document,Clause / Section,Note\ncriteria.md,Section 4.2,ok\n"
    )
    assert err_csv is None and rows_csv == [{"document": "criteria.md", "clause": "Section 4.2"}]

    rows_json, err_json = load_citation_register_rows(
        "register.json", json.dumps({"constraints": [{"governing_doc": "spec.pdf", "ref": "3.1"}]}).encode()
    )
    assert err_json is None and rows_json == [{"document": "spec.pdf", "clause": "3.1"}]

    wb = openpyxl.Workbook()
    ws0 = wb.active
    ws0.title = "Cover"
    ws0.append(["Title", "Value"])
    ws1 = wb.create_sheet("Constraint Register")
    ws1.append(["File", "Section"])
    ws1.append(["a.md", "2.0"])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    rows_xlsx, err_xlsx = load_citation_register_rows("out.xlsx", xbuf.getvalue())
    assert err_xlsx is None and rows_xlsx == [{"document": "a.md", "clause": "2.0"}]

    rows_bad, err_bad = load_citation_register_rows("bad.csv", b"id,value\n1,42\n")
    assert rows_bad == [] and err_bad is not None and "missing document/source column" in err_bad


def test_tool_registry_mark_document_verify_register_and_template_discovery(tmp_path) -> None:
    import asyncio
    import io
    import json
    import zipfile
    import openpyxl
    from megas.adapters.local_workspace import LocalWorkspaceAdapter
    from megas.runtime.engine import MegasPhysicalRuntime

    async def _run() -> None:
        (tmp_path / "templates").mkdir()
        (tmp_path / "output").mkdir()
        (tmp_path / "gov.md").write_text("Section 1.2: Allowable deflection L/360.", encoding="utf-8")
        (tmp_path / "old.md").write_text("Section 1.2: Allowable deflection L/240.", encoding="utf-8")
        (tmp_path / "register.csv").write_text("Source Document,Clause\ngov.md,Section 1.2\n", encoding="utf-8")

        tpl = openpyxl.Workbook()
        tws = tpl.active
        tws.title = "Schedule"
        tws.append(["Tag", "Rating"])
        tws.append(["T-1", 10])
        tpl.save(tmp_path / "templates" / "design_sheet_TEMPLATE.xlsx")

        out = openpyxl.Workbook()
        ows = out.active
        ows.title = "Schedule"
        ows.append(["Tag", "Other"])
        ows.append(["U-1", 20])
        out.save(tmp_path / "output" / "design_sheet.xlsx")

        zpath = tmp_path / "output" / "submission.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("register.csv", f"document,clause\n{tmp_path / 'old.md'},Section 1.2\n")

        run = MegasPhysicalRuntime(LocalWorkspaceAdapter(tmp_path), None, environment_name="local_workspace")
        # Role gating: verification_engineer (read-only) gets verify_register, NOT mark_document
        ro_names = {t["function"]["name"] for t in run.tools.defs_for_role(read_only=True)}
        rw_names = {t["function"]["name"] for t in run.tools.defs_for_role(read_only=False)}
        assert "verify_register" in ro_names and "mark_document" not in ro_names
        assert "mark_document" in rw_names and "verify_register" in rw_names

        await run.tools.execute("list_files", {})
        await run.tools.execute("read_file", {"path": "gov.md"})
        await run.tools.execute("read_file", {"path": "old.md"})
        await run.tools.execute("mark_document", {"path": "gov.md", "status": "governing"})
        await run.tools.execute("mark_document", {"path": "old.md", "status": "superseded", "superseded_by": "gov.md"})

        # Register referencing governing doc passes (use full path matching inventory)
        (tmp_path / "register.csv").write_text(f"Source Document,Clause\n{tmp_path / 'gov.md'},Section 1.2\n", encoding="utf-8")
        reg_ok = json.loads(await run.tools.execute("verify_register", {"path": "register.csv"}))
        assert reg_ok["status"] == "passed"

        # Register inside ZIP referencing superseded doc fails and survives refresh
        reg_bad = json.loads(await run.tools.execute("verify_register", {"path": "output/submission.zip", "zip_member": "register.csv"}))
        assert reg_bad["status"] == "failed"

        # Auto-discovered unique template catches missing header on output/design_sheet.xlsx
        res = json.loads(await run.tools.execute("verify_artifact", {"path": "output/design_sheet.xlsx"}))
        assert any(c["check_id"].endswith(":template_headers") and c["status"] == "failed" for c in res)

        # template_path rejected for non-XLSX deliverable
        err = await run.tools.execute("verify_artifact", {"path": "gov.md", "template_path": "templates/design_sheet_TEMPLATE.xlsx"})
        assert err.startswith("error:")

        await run._refresh_deterministic_verification()
        assert any(c.check_id.startswith("register:") and c.status == "failed" for c in run.verifier.checks)
        assert any(c.check_id.endswith(":template_headers") and c.status == "failed" for c in run.verifier.checks)

    asyncio.run(_run())
