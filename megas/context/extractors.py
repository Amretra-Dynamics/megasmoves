# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Real binary/structured document extractors for engineering context ingestion."""

from __future__ import annotations

from contextlib import closing
import csv
import io
import json
from typing import Any


def extract_text_from_bytes(path: str, raw: bytes, *, max_chars: int = 200_000) -> tuple[str, str]:
    """Extract searchable engineering text from binary or text project files.

    Returns `(extracted_text, extraction_kind)`.
    """
    lower = path.lower()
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
                for ws_f in wb_f.worksheets:
                    ws_v = wb_v[ws_f.title]
                    nrows = ws_f.max_row
                    lines.append(f"=== Sheet: {ws_f.title} ({nrows or '?'}x{ws_f.max_column or '?'}) ===")
                    ws_f.reset_dimensions()
                    ws_v.reset_dimensions()
                    paired = zip(ws_f.iter_rows(values_only=True), ws_v.iter_rows(values_only=True), strict=True)
                    for r_idx, (row, cached) in enumerate(paired, 1):
                        if r_idx > 250:
                            count = nrows - 250 if nrows and nrows > 250 else "additional"
                            lines.append(f"... ({count} more rows omitted)")
                            break
                        vals = []
                        for v, cv in zip(row, cached, strict=True):
                            if isinstance(v, str) and v.startswith("="):
                                vals.append(f"{v} [={cv}]" if cv is not None else v)
                            else:
                                vals.append("" if v is None else str(v))
                        if any(vals):
                            lines.append(f"R{r_idx}: " + " | ".join(vals))
                            written += len(lines[-1])
                            if written >= max_chars:
                                return "\n".join(lines)[:max_chars], "xlsx_sheets_and_formulas"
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
    if lower.endswith(".json"):
        try:
            obj: Any = json.loads(text)
            return json.dumps(obj, indent=2)[:max_chars], "json"
        except ValueError:
            pass
    return text[:max_chars], "text"
