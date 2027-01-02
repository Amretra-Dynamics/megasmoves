# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Multi-level independent engineering verification engine.

Levels implemented:
  1. Numerical verification (recomputation, NaN/Inf detection, tolerances, units)
  2. Physical verification (conservation laws, geometry clashes, limits)
  3. Requirements verification (explicit requirement -> evidence mapping)
  4. Cross-discipline verification (conflicting measurements/revisions across docs)
  5. Artifact verification (integrity, non-empty, JSON/CSV/YAML/XLSX/DOCX/PDF/IFC/DXF/PY/ZIP)

Every check uses explicit status: `passed`, `failed`, `uncertain`, `not_applicable`.
Unexecuted checks are NEVER marked `passed`.
"""

from __future__ import annotations

import ast
from contextlib import closing
import csv
import io
import json
import math
import re
from typing import Any, NamedTuple, Sequence
import zipfile

import yaml

from engineering.common.evidence import VerificationCheck, check_conservation, ple_score_preview
from engineering.common.units import check_dimensional_match
from matterpkg.packages.handlers import FORMULA_ERRORS, inspect_dxf_text, inspect_ifc_step


def verify_numeric_value(
    check_id: str,
    computed: float,
    expected: float,
    *,
    rel_tol: float = 1e-3,
    abs_tol: float = 1e-6,
    unit: str = "",
    hard_constraint: bool = True,
) -> VerificationCheck:
    if not (math.isfinite(computed) and math.isfinite(expected)):
        return VerificationCheck(check_id, "numerical", "failed", f"Non-finite value (computed={computed}, expected={expected})", hard_constraint, expected, computed, unit)
    ok = math.isclose(computed, expected, rel_tol=rel_tol, abs_tol=abs_tol)
    return VerificationCheck(
        check_id=check_id,
        category="numerical",
        status="passed" if ok else "failed",
        summary=(
            f"Recomputed {computed:.6g} {unit} matches {expected:.6g} {unit}"
            if ok
            else f"Mismatch: recomputed {computed:.6g} {unit} vs {expected:.6g} {unit} (diff={computed - expected:.6g})"
        ),
        hard_constraint=hard_constraint,
        expected=expected,
        actual=computed,
        unit=unit,
    )


def verify_unit_consistency(check_id: str, unit_a: str, unit_b: str, *, hard_constraint: bool = True) -> VerificationCheck:
    res = check_dimensional_match(unit_a, unit_b)
    return VerificationCheck(
        check_id=check_id,
        category="numerical",
        status="passed" if res["compatible"] else "failed",
        summary=str(res["reason"]),
        hard_constraint=hard_constraint,
        expected=unit_a,
        actual=unit_b,
    )


def verify_requirements_coverage(
    requirements: Sequence[dict[str, Any]],
) -> list[VerificationCheck]:
    """Verify every explicit requirement maps to concrete evidence."""
    checks: list[VerificationCheck] = []
    for req in requirements:
        rid = str(req.get("id", "req"))
        desc = str(req.get("description", ""))
        refs = tuple(str(r) for r in (req.get("evidence_refs") or []) if str(r).strip())
        if req.get("not_applicable"):
            checks.append(VerificationCheck(f"req:{rid}", "requirements", "not_applicable", desc or "Marked N/A", False))
        elif req.get("executed") is False:
            checks.append(VerificationCheck(f"req:{rid}", "requirements", "uncertain", f"Unexecuted requirement: {desc}", bool(req.get("hard", True))))
        elif not refs:
            checks.append(VerificationCheck(f"req:{rid}", "requirements", "failed", f"Missing evidence reference for: {desc}", bool(req.get("hard", True))))
        else:
            checks.append(VerificationCheck(f"req:{rid}", "requirements", "passed", f"Covered with evidence: {desc}", bool(req.get("hard", True)), evidence_refs=refs))
    return checks


def verify_cross_discipline_consistency(conflicts: Sequence[dict[str, Any]]) -> VerificationCheck:
    if not conflicts:
        return VerificationCheck(
            check_id="cross_discipline:conflicts",
            category="cross_discipline",
            status="passed",
            summary="No conflicting measurements, equipment ratings, or constraints detected across indexed sources.",
            hard_constraint=True,
        )
    summary_items = [f"{c.get('category')}:{c.get('key')}" for c in conflicts[:8]]
    return VerificationCheck(
        check_id="cross_discipline:conflicts",
        category="cross_discipline",
        status="failed",
        summary=f"Detected {len(conflicts)} cross-document conflict(s): {', '.join(summary_items)}",
        hard_constraint=True,
        actual=len(conflicts),
        expected=0,
    )


def verify_citation_register(
    rows: Sequence[dict[str, Any]],
    context_store: Any,
    *,
    min_precision: float = 0.60,
    max_rows: int = 150,
    hard_constraint: bool = True,
) -> VerificationCheck:
    """Audit a requirement/constraint citation register for revision hygiene and precision.

    Detects citations to missing documents, superseded revisions, other-asset studies,
    and missing clause tokens (when the cited document text is indexed).
    """
    judged = list(rows)[:max_rows]
    if not judged:
        return VerificationCheck(
            "register:citations",
            "requirements",
            "failed",
            "Citation register is empty (0 rows).",
            hard_constraint,
            f">= {min_precision:.2f}",
            0.0,
        )
    inventory = getattr(context_store, "inventory", {})
    documents = getattr(context_store, "documents", {})
    wrong: list[str] = []
    unverified = 0
    for idx, row in enumerate(judged, start=1):
        doc_ref = str(row.get("document", "")).strip()
        clause = str(row.get("clause", "")).strip()
        if not doc_ref or doc_ref not in inventory:
            wrong.append(f"row {idx}: missing doc {doc_ref!r}")
            continue
        meta = inventory[doc_ref]
        if getattr(meta, "doc_status", "unclassified") == "superseded":
            wrong.append(f"row {idx}: superseded doc {doc_ref!r}")
            continue
        if getattr(meta, "doc_status", "unclassified") == "other_asset":
            wrong.append(f"row {idx}: other-asset doc {doc_ref!r}")
            continue
        doc_obj = documents.get(doc_ref)
        if doc_obj is None:
            unverified += 1
        elif clause and clause.lower() not in doc_obj.content.lower():
            wrong.append(f"row {idx}: clause {clause!r} not found in {doc_ref!r}")

    claimed = len(judged)
    precision = 1.0 - (len(wrong) / claimed)
    if precision < min_precision or wrong:
        status = "failed" if precision < min_precision else ("uncertain" if unverified else "failed")
        detail = "; ".join(wrong[:6])
        return VerificationCheck(
            "register:citations",
            "requirements",
            status,
            f"Citation register precision {precision:.3f} ({len(wrong)} wrong / {claimed} claimed, min {min_precision:.2f}): {detail}",
            hard_constraint,
            min_precision,
            round(precision, 4),
        )
    if unverified:
        return VerificationCheck(
            "register:citations",
            "requirements",
            "uncertain",
            f"No wrong citations found, but {unverified}/{claimed} row(s) reference unindexed document text.",
            hard_constraint,
            min_precision,
            round(precision, 4),
        )
    return VerificationCheck(
        "register:citations",
        "requirements",
        "passed",
        f"All {claimed} citation row(s) match governing indexed documents and clauses (precision 1.000).",
        hard_constraint,
        min_precision,
        1.0,
    )


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"Non-finite JSON number: {token[:48]}")
    return value


def _verify_csv(path: str, raw: bytes) -> VerificationCheck:
    rows = 0
    errors: list[str] = []
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="") as stream:
        for line, row in enumerate(csv.reader(stream, strict=True), 1):
            if not any(cell.strip() for cell in row):
                continue
            rows += 1
            for index, cell in enumerate(row, 1):
                if "#" not in cell or len(errors) >= 5:
                    continue
                for token in FORMULA_ERRORS:
                    if token in cell:
                        errors.append(f"row {line} column {index}: {token}")
                        break
    ok = bool(rows) and not errors
    return VerificationCheck(
        f"artifact:{path}:csv", "artifact", "passed" if ok else "failed",
        f"CSV parsed ({rows} nonblank rows)" if ok else f"CSV error(s): {errors or ['empty']}", True,
    )


def _verify_xlsx(path: str, raw: bytes) -> VerificationCheck:
    import openpyxl

    errors: list[str] = []
    uncached: list[str] = []
    header_only_sheets: list[str] = []
    populated = False
    # Stream both XML views in lockstep. Looking up cached values by coordinate
    # would repeatedly scan data in read-only mode and expand sparse sheets.
    with closing(openpyxl.load_workbook(io.BytesIO(raw), read_only=True)) as formulas, \
         closing(openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)) as cached:
        for sheet in formulas.worksheets:
            values = cached[sheet.title]
            sheet.reset_dimensions()
            values.reset_dimensions()
            nonblank_rows = 0
            for row, saved in zip(sheet.iter_rows(), values.iter_rows(), strict=True):
                row_has_data = False
                for cell, value in zip(row, saved, strict=True):
                    if cell.value is None:
                        continue
                    populated = True
                    row_has_data = True
                    if isinstance(cell.value, str) and cell.value.startswith("=") and value.value is None:
                        if len(uncached) < 5:
                            uncached.append(f"{sheet.title}!{cell.coordinate}")
                    for candidate in (cell, value):
                        text = candidate.value
                        if isinstance(text, str) and "#" in text and len(errors) < 5:
                            token = next((s for s in FORMULA_ERRORS if s in text), None)
                            if token:
                                errors.append(f"{sheet.title}!{cell.coordinate}:{token}")
                                break
                if row_has_data:
                    nonblank_rows += 1
            if nonblank_rows <= 1:
                header_only_sheets.append(sheet.title)
        count = len(formulas.worksheets)
    if not populated or errors:
        return VerificationCheck(
            f"artifact:{path}:xlsx", "artifact", "failed",
            f"XLSX error(s): {errors or ['no populated cells']}", True,
        )
    if uncached:
        return VerificationCheck(
            f"artifact:{path}:xlsx", "artifact", "failed",
            f"XLSX has uncached formula value(s) ({', '.join(uncached)}): recalculate via LibreOffice (--headless --convert-to xlsx) because graders read data_only=True",
            True,
        )
    if count >= 2 and header_only_sheets:
        return VerificationCheck(
            f"artifact:{path}:xlsx", "artifact", "uncertain",
            f"XLSX valid ({count} sheets) but {len(header_only_sheets)} sheet(s) are empty/header-only: {', '.join(header_only_sheets[:8])}",
            True,
        )
    return VerificationCheck(
        f"artifact:{path}:xlsx", "artifact", "passed",
        f"XLSX valid ({count} sheet(s))", True,
    )


def _verify_zip(path: str, raw: bytes) -> VerificationCheck:
    """Check transport integrity, archive hygiene, and embedded machine-readable deliverables."""
    import posixpath

    check_id = f"artifact:{path}:zip"
    outer_base = posixpath.basename(path).lower()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        files = [item for item in zf.infolist() if not item.is_dir()]
        if not any(item.file_size for item in files):
            return VerificationCheck(check_id, "artifact", "failed", "ZIP contains no nonempty files", True)
        if len({item.filename for item in files}) != len(files):
            return VerificationCheck(check_id, "artifact", "failed", "ZIP contains duplicate file names", True)
        junk = [
            item.filename for item in files
            if posixpath.basename(item.filename).lower() in (".keep", ".ds_store", "thumbs.db")
            or item.filename.startswith("__MACOSX/")
        ]
        if junk:
            return VerificationCheck(check_id, "artifact", "failed", f"ZIP contains stray junk file(s): {', '.join(junk[:5])}", True)
        nested_self = [
            item.filename for item in files
            if item.filename.lower().endswith(".zip") and posixpath.basename(item.filename).lower() == outer_base
        ]
        if nested_self:
            return VerificationCheck(check_id, "artifact", "failed", f"ZIP nests itself ({', '.join(nested_self[:3])}); exclude outer archive when zipping", True)
        if len(files) > 4096 or sum(item.file_size for item in files) > 64 * 1024**2:
            return VerificationCheck(check_id, "artifact", "uncertain", "ZIP exceeds in-memory verification budget", True)
        bad = zf.testzip()
        if bad is not None:
            return VerificationCheck(check_id, "artifact", "failed", f"ZIP corrupt entry: {bad}", True)
        inspected = 0
        uncertain_notes: list[str] = []
        for item in files:
            if not item.filename.lower().endswith((".json", ".csv", ".xlsx", ".ifc", ".dxf", ".py")):
                continue
            if item.file_size > 8 * 1024**2:
                uncertain_notes.append(f"Large result needs separate review: {item.filename}")
                continue
            for check in verify_artifact_bytes(item.filename, zf.read(item)):
                if check.status == "failed":
                    return VerificationCheck(check_id, "artifact", "failed", f"{item.filename}: {check.summary}", True)
                if check.status == "uncertain":
                    uncertain_notes.append(f"{item.filename}: {check.summary}")
            inspected += 1
    if uncertain_notes:
        return VerificationCheck(
            check_id, "artifact", "uncertain",
            f"ZIP integrity OK ({len(files)} files, {inspected} checked); review: {'; '.join(uncertain_notes[:3])}", True,
        )
    return VerificationCheck(check_id, "artifact", "passed", f"ZIP integrity OK ({len(files)} files, {inspected} deliverables checked)", True)


class NumericBound(NamedTuple):
    """An inclusive range for one value in a delivered JSON document."""
    pointer: str
    minimum: int | float | None
    maximum: int | float | None

    @classmethod
    def parse(cls, spec: Any) -> NumericBound:
        if not isinstance(spec, dict) or set(spec) - {"pointer", "minimum", "maximum"}:
            raise ValueError("Each bound requires a JSON pointer and minimum, maximum or both")
        pointer = spec.get("pointer")
        if not isinstance(pointer, str) or len(pointer) > 512 or not re.fullmatch(r"(?:/(?:[^~]|~[01])*)?", pointer):
            raise ValueError("Expected a JSON pointer such as /results/0/load")
        for field in ("minimum", "maximum"):
            if field in spec and not _is_number(spec[field]):
                raise ValueError(f"{field} must be a finite number")
        low, high = spec.get("minimum"), spec.get("maximum")
        if low is None and high is None:
            raise ValueError("Supply minimum, maximum or both")
        if low is not None and high is not None and high < low:
            raise ValueError("maximum must be at least minimum")
        return cls(pointer, low, high)

    def check(self, path: str, index: int, document: Any) -> VerificationCheck:
        value = document
        for token in self.pointer.split("/")[1:]:
            key = token.replace("~1", "/").replace("~0", "~")
            if isinstance(value, dict):
                value = value.get(key)
            elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key) and int(key) < len(value):
                value = value[int(key)]
            else:
                value = None
                break
        actual = value if _is_number(value) else None
        ok = (actual is not None and (self.minimum is None or actual >= self.minimum)
              and (self.maximum is None or actual <= self.maximum))
        limits = f"[{self.minimum if self.minimum is not None else '-inf'}, {self.maximum if self.maximum is not None else 'inf'}]"
        return VerificationCheck(
            f"artifact:{path}:bound_{index}", "artifact", "passed" if ok else "failed",
            f"{self.pointer or '(root)'} expected {limits}, found {actual if actual is not None else 'missing or nonnumeric'}",
            True, limits, actual,
        )


def _is_number(value: Any) -> bool:
    return type(value) is int or (isinstance(value, float) and math.isfinite(value))


def verify_artifact_bytes(
    path: str, raw: bytes, *, required_sections: Sequence[str] = (), numeric_bounds: Sequence[NumericBound] = (),
) -> list[VerificationCheck]:
    """Inspect deliverable bytes according to format and verify structural/formula integrity."""
    checks: list[VerificationCheck] = []
    if len(raw) == 0:
        return [VerificationCheck(f"artifact:{path}:nonempty", "artifact", "failed", f"File {path} is empty (0 bytes)", True)]
    checks.append(VerificationCheck(f"artifact:{path}:nonempty", "artifact", "passed", f"File {path} has {len(raw)} bytes", True, "> 0", len(raw), "bytes"))

    lower = path.lower()
    try:
        if lower.endswith(".json"):
            document = json.loads(raw.decode("utf-8"), parse_constant=_finite_float, parse_float=_finite_float)
            checks.append(VerificationCheck(f"artifact:{path}:parse", "artifact", "passed", "Valid UTF-8 JSON", True))
            checks.extend(bound.check(path, index, document) for index, bound in enumerate(numeric_bounds))
        elif lower.endswith((".yaml", ".yml")):
            yaml.safe_load(raw.decode("utf-8"))
            checks.append(VerificationCheck(f"artifact:{path}:parse", "artifact", "passed", "Valid YAML", True))
        elif lower.endswith(".py"):
            ast.parse(raw.decode("utf-8"), filename=path)
            checks.append(VerificationCheck(f"artifact:{path}:syntax", "artifact", "passed", "Valid Python AST syntax", True))
        elif lower.endswith(".csv"):
            checks.append(_verify_csv(path, raw))
        elif lower.endswith(".xlsx"):
            checks.append(_verify_xlsx(path, raw))
        elif lower.endswith(".docx"):
            import docx

            doc = docx.Document(io.BytesIO(raw))
            chunks = [p.text for p in doc.paragraphs]
            for tbl in doc.tables:
                for row in tbl.rows:
                    chunks.append(" | ".join(cell.text for cell in row.cells))
            text = "\n".join(chunks)
            missing = [s for s in required_sections if s.lower() not in text.lower()]
            ok = len(text.strip()) > 0 and not missing
            checks.append(
                VerificationCheck(
                    f"artifact:{path}:docx",
                    "artifact",
                    "passed" if ok else "failed",
                    f"DOCX readable ({len(doc.paragraphs)} paragraphs, {len(doc.tables)} tables)"
                    if ok
                    else f"DOCX missing content/sections: {missing or ['empty body']}",
                    True,
                )
            )
        elif lower.endswith(".pdf"):
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            n_pages = len(reader.pages)
            pdf_text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
            missing = [s for s in required_sections if s.lower() not in pdf_text.lower()]
            ok = n_pages > 0 and not missing
            checks.append(
                VerificationCheck(
                    f"artifact:{path}:pdf",
                    "artifact",
                    "passed" if ok else "failed",
                    f"PDF readable ({n_pages} page(s), {len(pdf_text.split())} extracted words)"
                    if ok
                    else f"PDF missing pages or required sections: {missing or ['0 pages']}",
                    True,
                )
            )
        elif lower.endswith(".zip"):
            checks.append(_verify_zip(path, raw))
        elif lower.endswith(".ifc"):
            res = inspect_ifc_step(raw.decode("utf-8", errors="replace"))
            err_note = f", errors={res['syntax_errors'][:4]}" if res.get("syntax_errors") else ""
            checks.append(VerificationCheck(f"artifact:{path}:ifc", "artifact", res["status"], f"IFC schema={res['schema']}, entities={res['entity_count']}, dup_guids={res['duplicate_guid_count']}{err_note}", True))
        elif lower.endswith(".dxf"):
            res = inspect_dxf_text(raw.decode("utf-8", errors="replace"))
            checks.append(VerificationCheck(f"artifact:{path}:dxf", "artifact", res["status"], f"DXF version={res['version']}, layers={len(res['layers'])}, entities={res['total_entities']}", True))
        elif lower.endswith((".md", ".txt")):
            text = raw.decode("utf-8")
            missing = [s for s in required_sections if s.lower() not in text.lower()]
            ok = bool(text.strip()) and not missing
            checks.append(VerificationCheck(f"artifact:{path}:text", "artifact", "passed" if ok else "failed", f"Text deliverable valid ({len(text.split())} words)" if ok else f"Missing required section(s): {missing}", True))
        else:
            checks.append(VerificationCheck(f"artifact:{path}:format", "artifact", "uncertain", f"Binary/unspecialized extension {path}; size checked only, deep inspection not executed", False))
    except Exception as exc:  # noqa: BLE001
        checks.append(VerificationCheck(f"artifact:{path}:parse", "artifact", "failed", f"Artifact parse failure ({type(exc).__name__}): {exc}", True))
    return checks


class VerificationReport:
    """Aggregates deterministic and model-assisted checks without inflating unexecuted checks."""

    def __init__(self, mission_id: str):
        self.mission_id = mission_id
        self.checks: list[VerificationCheck] = []
        self.independent_review_verdict: str | None = None
        self.independent_review_notes: str = ""

    def add(self, check: VerificationCheck) -> None:
        self.checks.append(check)

    def extend(self, checks: Sequence[VerificationCheck]) -> None:
        self.checks.extend(checks)

    def counts(self) -> dict[str, int]:
        out = {"passed": 0, "failed": 0, "uncertain": 0, "not_applicable": 0}
        for c in self.checks:
            out[c.status] += 1
        return out

    def overall_status(self) -> str:
        if any(c.status == "failed" for c in self.checks):
            return "failed"
        verdict = (self.independent_review_verdict or "").upper()
        if verdict == "UNCERTAIN":
            return "uncertain"
        if verdict and verdict != "PASS":
            return "failed"
        if not self.checks or any(c.status == "uncertain" for c in self.checks):
            return "uncertain"
        return "passed"

    def review_snapshot(self) -> str:
        """Compact, complete JSON for model review. Keep late failures visible."""
        ranked = sorted(
            self.checks,
            key=lambda c: ({"failed": 0, "uncertain": 1, "passed": 2, "not_applicable": 3}[c.status], not c.hard_constraint),
        )
        rows: list[dict[str, Any]] = []
        snapshot = {
            "overall_status": self.overall_status(),
            "counts": self.counts(),
            "independent_review_verdict": self.independent_review_verdict,
            "independent_review_notes": self.independent_review_notes[:1200],
            "checks": rows,
            "omitted_checks": len(ranked),
        }
        remaining = 8000 - len(json.dumps(snapshot, ensure_ascii=False))
        for check in ranked:
            row = {
                "check_id": check.check_id[:280], "status": check.status,
                "hard": check.hard_constraint, "summary": check.summary[:400],
            }
            remaining -= len(json.dumps(row, ensure_ascii=False)) + 2
            if remaining < 0:
                break
            rows.append(row)
        snapshot["omitted_checks"] = len(ranked) - len(rows)
        return json.dumps(snapshot, ensure_ascii=False)

    def to_dict(self, *, objective: float | None = None, o_naive: float = 0.0) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "overall_status": self.overall_status(),
            "counts": self.counts(),
            "ple_score_preview": ple_score_preview(self.checks, objective=objective, o_naive=o_naive),
            "independent_review_verdict": self.independent_review_verdict,
            "independent_review_notes": self.independent_review_notes,
            "checks": [c.to_dict() for c in self.checks],
        }
