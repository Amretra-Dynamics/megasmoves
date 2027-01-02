# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Real binary/structured document extractors for engineering context ingestion."""

from __future__ import annotations

from contextlib import closing
import csv
import hashlib
import io
import itertools
import json
import posixpath
import re
import struct
from typing import Any
import zipfile

from matterpkg.packages.handlers import inspect_dxf_text, inspect_ifc_step

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff")
_OPAQUE_CAD_EXTS = (".dwg", ".rvt")
_STRUCTURED_TEXT_SUMMARY_LIMIT = 24_000
_ARCHIVE_JUNK_NAMES = frozenset({".keep", ".ds_store", "thumbs.db"})


def _is_junk_member(member_path: str) -> bool:
    norm = member_path.replace("\\", "/")
    base = posixpath.basename(norm).lower()
    parts = [p.lower() for p in norm.split("/") if p]
    return (
        base in _ARCHIVE_JUNK_NAMES
        or base.startswith("~$")
        or base.endswith(".pyc")
        or "__macosx" in parts
        or "__pycache__" in parts
    )


def _is_unsafe_member(member_path: str) -> bool:
    norm = member_path.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return True
    return ".." in [p for p in norm.split("/") if p]


def _extract_zip_manifest(path: str, raw: bytes, max_chars: int) -> tuple[str, str]:
    outer_base = posixpath.basename(path).lower()
    digest = hashlib.sha256(raw).hexdigest()[:16]
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            files = [zi for zi in zf.infolist() if not zi.is_dir()]
            total_bytes = sum(zi.file_size for zi in files)
            unsafe = [zi.filename for zi in files if _is_unsafe_member(zi.filename)]
            junk = [zi.filename for zi in files if _is_junk_member(zi.filename)]
            self_nested = [
                zi.filename for zi in files
                if zi.filename.lower().endswith(".zip") and posixpath.basename(zi.filename).lower() == outer_base
            ]
            lines = [
                f"ZIP manifest: {posixpath.basename(path)} ({len(files)} file(s), {len(raw)} archive bytes, {total_bytes} uncompressed bytes, sha256={digest})"
            ]
            if unsafe:
                lines.append(f"WARNING unsafe path(s): {', '.join(unsafe[:8])}")
            if junk:
                lines.append(f"WARNING junk member(s): {', '.join(junk[:8])}")
            if self_nested:
                lines.append(f"WARNING self-nested archive: {', '.join(self_nested[:4])}")
            for zi in files[:200]:
                lines.append(f"- {zi.filename} ({zi.file_size} B, compressed {zi.compress_size} B)")
            if len(files) > 200:
                lines.append(f"... ({len(files) - 200} more entries omitted)")
            lines.append("Use verify_artifact for deep member validation or python3/zipfile via bash to inspect member contents.")
            return "\n".join(lines)[:max_chars], "zip_manifest"
    except zipfile.BadZipFile as exc:
        return f"(ZIP extraction failed: BadZipFile: {exc})", "zip_error"


def _extract_binary_metadata(path: str, raw: bytes, kind: str) -> tuple[str, str]:
    digest = hashlib.sha256(raw).hexdigest()[:16]
    extra = ""
    if path.lower().endswith(".png") and len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        width, height = struct.unpack(">II", raw[16:24])
        extra = f", {width}x{height}px"
    label = "Binary image" if kind == "binary_image" else "Binary CAD/BIM file"
    return f"({label} {path}, {len(raw)} bytes{extra}, sha256={digest} — inspect metadata/contents with python3 via bash)", kind


def extract_text_from_bytes(path: str, raw: bytes, *, max_chars: int = 200_000) -> tuple[str, str]:
    """Extract searchable engineering text from binary or text project files.

    Returns `(extracted_text, extraction_kind)`.
    """
    lower = path.lower()
    if lower.endswith(".zip"):
        return _extract_zip_manifest(path, raw, max_chars)

    if lower.endswith(_IMAGE_EXTS):
        return _extract_binary_metadata(path, raw, "binary_image")

    if lower.endswith(_OPAQUE_CAD_EXTS):
        return _extract_binary_metadata(path, raw, "binary_cad")

    if lower.endswith(".pdf"):
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            chunks = []
            total_chars = 0
            omitted_pages = 0
            num_pages = len(reader.pages)
            for idx, page in enumerate(reader.pages, 1):
                txt = page.extract_text() or ""
                if txt.strip():
                    chunk = f"--- Page {idx} ---\n{txt}"
                    chunks.append(chunk)
                    total_chars += len(chunk) + 2
                    if total_chars >= max_chars:
                        omitted_pages = num_pages - idx
                        break
            joined = "\n\n".join(chunks) or f"(PDF with {num_pages} page(s); no extractable text — may be scanned image)"
            if omitted_pages > 0:
                suffix = f"\n\n... ({omitted_pages} more page(s) omitted past max_chars={max_chars})"
                return (joined[: max_chars - len(suffix)] + suffix), "pdf_text"
            return joined[:max_chars], "pdf_text"
        except Exception as exc:  # noqa: BLE001
            return f"(PDF extraction failed: {type(exc).__name__}: {exc})", "pdf_error"

    if lower.endswith(".docx"):
        try:
            import docx

            doc = docx.Document(io.BytesIO(raw))
            parts: list[str] = []
            for p in doc.paragraphs:
                if p.text.strip():
                    parts.append(p.text)
            for t_idx, table in enumerate(doc.tables, 1):
                parts.append(f"--- Table {t_idx} ---")
                for row in table.rows:
                    parts.append(" | ".join(cell.text.replace("\n", " ").strip() for cell in row.cells))
            return "\n".join(parts)[:max_chars], "docx_text_and_tables"
        except Exception as exc:  # noqa: BLE001
            return f"(DOCX extraction failed: {type(exc).__name__}: {exc})", "docx_error"

    if lower.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl

            lines: list[str] = []
            written = 0
            with closing(openpyxl.load_workbook(io.BytesIO(raw), read_only=True)) as wb_f, \
                 closing(openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)) as wb_v:
                sheets = wb_f.worksheets
                n_sheets = max(1, len(sheets))
                sheet_index = [
                    f"{ws.title} ({ws.max_row or '?'}x{ws.max_column or '?'})"
                    for ws in sheets
                ]
                header_line = f"Sheets ({len(sheets)}): " + ", ".join(sheet_index)
                lines.append(header_line)
                written += len(header_line)
                per_sheet_rows = min(250, max(20, 400 // n_sheets))
                per_sheet_budget = max(2000, max_chars // n_sheets)
                for s_idx, ws_f in enumerate(sheets):
                    ws_v = wb_v[ws_f.title]
                    nrows = ws_f.max_row
                    s_head = f"=== Sheet: {ws_f.title} ({nrows or '?'}x{ws_f.max_column or '?'}) ==="
                    lines.append(s_head)
                    written += len(s_head)
                    sheet_written = 0
                    ws_f.reset_dimensions()
                    ws_v.reset_dimensions()
                    paired = itertools.zip_longest(
                        ws_f.iter_rows(values_only=True),
                        ws_v.iter_rows(values_only=True),
                        fillvalue=(),
                    )
                    for r_idx, (row, cached) in enumerate(paired, 1):
                        if r_idx > per_sheet_rows:
                            count = nrows - per_sheet_rows if nrows and nrows > per_sheet_rows else "additional"
                            lines.append(f"... ({count} more rows omitted)")
                            break
                        vals = []
                        for v, cv in itertools.zip_longest(row, cached, fillvalue=None):
                            ftext = v if (isinstance(v, str) and v.startswith("=")) else (
                                v.text if isinstance(getattr(v, "text", None), str) and v.text.startswith("=") else None
                            )
                            if ftext is not None:
                                vals.append(f"{ftext} [={cv}]" if cv is not None else ftext)
                            else:
                                vals.append("" if v is None else str(v))
                        if any(vals):
                            line = f"R{r_idx}: " + " | ".join(vals)
                            lines.append(line)
                            written += len(line)
                            sheet_written += len(line)
                            if written >= max_chars:
                                return "\n".join(lines)[:max_chars], "xlsx_sheets_and_formulas"
                            if s_idx < n_sheets - 1 and sheet_written >= per_sheet_budget:
                                lines.append(f"... (sheet truncated at {per_sheet_budget} chars so remaining sheets stay visible)")
                                break
            return "\n".join(lines)[:max_chars], "xlsx_sheets_and_formulas"
        except Exception as exc:  # noqa: BLE001
            return f"(XLSX extraction failed: {type(exc).__name__}: {exc})", "xlsx_error"

    if lower.endswith(".csv"):
        lines = []
        count = 0
        with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", errors="replace", newline="") as stream:
            try:
                for count, row in enumerate(csv.reader(stream), 1):
                    if count <= 300:
                        lines.append(" | ".join(row))
            except csv.Error as exc:
                return f"(CSV extraction failed: {exc})", "csv_error"
        preview = "\n".join(lines)
        if count > 300:
            preview += f"\n... ({count - 300} more CSV rows)"
        return preview[:max_chars], "csv_rows"

    if b"\0" in raw[:8192]:
        return f"(Binary file {path}, {len(raw)} bytes — inspect metadata/contents with python3 via bash)", "binary"

    text = raw.decode("utf-8", errors="replace")
    if lower.endswith(".ifc"):
        info = inspect_ifc_step(text)
        err_part = f", syntax_errors={info['syntax_errors'][:4]}" if info["syntax_errors"] else ""
        head = (
            f"[IFC summary: status={info['status']}, schema={info['schema']}, "
            f"entities={info['entity_count']}, dup_guids={info['duplicate_guid_count']}{err_part}]"
        )
        if len(text) > _STRUCTURED_TEXT_SUMMARY_LIMIT:
            cap = min(max_chars, _STRUCTURED_TEXT_SUMMARY_LIMIT)
            body = text[: cap - len(head) - 120]
            return (
                f"{head}\n{body}\n... ({len(text) - len(body)} more IFC chars omitted; inspect with python3/ifcopenshell via bash)",
                "ifc_summary",
            )
        return f"{head}\n{text}"[:max_chars], "ifc_text"

    if lower.endswith(".dxf"):
        info = inspect_dxf_text(text)
        head = (
            f"[DXF summary: status={info['status']}, version={info['version']}, "
            f"layers={len(info['layers'])} ({', '.join(info['layers'][:12])}), "
            f"entities={info['total_entities']}]"
        )
        if len(text) > _STRUCTURED_TEXT_SUMMARY_LIMIT:
            cap = min(max_chars, _STRUCTURED_TEXT_SUMMARY_LIMIT)
            body = text[: cap - len(head) - 120]
            return (
                f"{head}\n{body}\n... ({len(text) - len(body)} more DXF chars omitted; inspect with python3/ezdxf via bash)",
                "dxf_summary",
            )
        return f"{head}\n{text}"[:max_chars], "dxf_text"

    if lower.endswith(".json"):
        try:
            obj: Any = json.loads(text)
            return json.dumps(obj, indent=2)[:max_chars], "json"
        except ValueError:
            pass
    return text[:max_chars], "text"
