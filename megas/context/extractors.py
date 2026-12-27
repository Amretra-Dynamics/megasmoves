# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Real binary/structured document extractors for engineering context ingestion."""

from __future__ import annotations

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

            wb_f = openpyxl.load_workbook(io.BytesIO(raw), data_only=False)
            wb_v = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
            lines: list[str] = []
            try:
                for sheet in wb_f.sheetnames:
                    ws_f, ws_v = wb_f[sheet], wb_v[sheet]
                    lines.append(f"=== Sheet: {sheet} ({ws_f.max_row}x{ws_f.max_column}) ===")
                    for r_idx, row in enumerate(ws_f.iter_rows(values_only=False), 1):
                        if r_idx > 250:
                            lines.append(f"... ({ws_f.max_row - 250} more rows omitted)")
                            break
                        vals = []
                        for cell in row:
                            v = cell.value
                            cv = ws_v[cell.coordinate].value
                            if isinstance(v, str) and v.startswith("="):
                                vals.append(f"{v} [={cv}]" if cv is not None else v)
                            else:
                                vals.append("" if v is None else str(v))
                        if any(vals):
                            lines.append(f"R{r_idx}: " + " | ".join(vals))
            finally:
                wb_f.close()
                wb_v.close()
            return "\n".join(lines)[:max_chars], "xlsx_sheets_and_formulas"
        except Exception as exc:  # noqa: BLE001
            return f"(XLSX extraction failed: {type(exc).__name__}: {exc})", "xlsx_error"

    if lower.endswith(".csv"):
        text = raw.decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        preview = "\n".join(" | ".join(r) for r in rows[:300])
        if len(rows) > 300:
            preview += f"\n... ({len(rows) - 300} more CSV rows)"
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
