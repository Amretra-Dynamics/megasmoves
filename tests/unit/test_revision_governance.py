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
