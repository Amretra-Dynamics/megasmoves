# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Pure-Python handlers for the 14 bundled MatterPkg engineering capability packages."""

from __future__ import annotations

import ast
import base64
import csv
import io
import math
import operator
import re
from typing import Any, Mapping, Sequence

from engineering.civil import calculations as civil_calc
from engineering.common import evidence as common_ev
from engineering.common import units as common_units
from engineering.electrical import calculations as elec_calc
from engineering.mechanical import calculations as mech_calc
from engineering.structural import calculations as struct_calc

# ---- 1. Units & Dimensional ----


def units_convert(value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
    converted = common_units.convert(value, from_unit, to_unit)
    return {"value": converted, "unit": to_unit, "from_value": value, "from_unit": from_unit}


def units_check_match(unit_a: str, unit_b: str) -> dict[str, Any]:
    return common_units.check_dimensional_match(unit_a, unit_b)


# ---- 2. Numerical Compute (safe AST evaluator, NO raw eval) ----

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_SAFE_FUNCS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "min": min,
    "max": max,
    "pi": math.pi,
    "e": math.e,
}


def safe_eval_expression(expression: str, variables: Mapping[str, float] | None = None) -> dict[str, Any]:
    env = dict(variables or {})
    tree = ast.parse(expression, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                return float(env[node.id])
            if node.id in _SAFE_FUNCS and isinstance(_SAFE_FUNCS[node.id], float):
                return _SAFE_FUNCS[node.id]
            raise ValueError(f"Unknown symbol in expression: {node.id!r}")
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            if isinstance(node.op, ast.Pow):
                right = _eval(node.right)
                if abs(right) > 100:
                    raise ValueError("Exponent magnitude exceeds safety limit (100)")
                return float(_SAFE_OPS[ast.Pow](_eval(node.left), right))
            return float(_SAFE_OPS[type(node.op)](_eval(node.left), _eval(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            fn = _SAFE_FUNCS[node.func.id]
            if not callable(fn):
                raise ValueError(f"{node.func.id!r} is a constant, not a function")
            args = [_eval(a) for a in node.args]
            return float(fn(*args))
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    result = _eval(tree)
    if not math.isfinite(result):
        raise ValueError(f"Non-finite expression result: {result!r}")
    return {"expression": expression, "value": result}


def linear_interpolate(x: float, xs: Sequence[float], ys: Sequence[float]) -> dict[str, Any]:
    if len(xs) != len(ys) or len(xs) < 2:
        raise ValueError("Need matching xs and ys arrays of length >= 2")
    if any(b <= a for a, b in zip(xs, xs[1:])):
        raise ValueError("xs must be strictly increasing")
    if x < xs[0] or x > xs[-1]:
        raise ValueError(f"x={x} is outside table range [{xs[0]}, {xs[-1]}]; refusing silent extrapolation")
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            t = (x - xs[i]) / (xs[i + 1] - xs[i])
            return {"x": x, "y": ys[i] + t * (ys[i + 1] - ys[i]), "interpolated": True}
    raise ValueError("Interpolation failed")


# ---- 3. Symbolic / Linear Algebra ----


def solve_linear_system(matrix_a: Sequence[Sequence[float]], vector_b: Sequence[float]) -> dict[str, Any]:
    """Solve `A x = b` via Gaussian elimination with partial pivoting (pure Python)."""
    n = len(vector_b)
    if n == 0 or len(matrix_a) != n or any(len(row) != n for row in matrix_a):
        raise ValueError("A must be a non-empty square matrix matching vector b")
    a = [[float(v) for v in row] for row in matrix_a]
    b = [float(v) for v in vector_b]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-14:
            raise ValueError("Matrix is singular or nearly singular")
        a[col], a[pivot] = a[pivot], a[col]
        b[col], b[pivot] = b[pivot], b[col]
        for row in range(col + 1, n):
            factor = a[row][col] / a[col][col]
            for k in range(col, n):
                a[row][k] -= factor * a[col][k]
            b[row] -= factor * b[col]
    x = [0.0] * n
    for row in range(n - 1, -1, -1):
        rhs = b[row] - sum(a[row][k] * x[k] for k in range(row + 1, n))
        x[row] = rhs / a[row][row]
    # Compute residual for verification
    max_res = max(abs(sum(matrix_a[i][j] * x[j] for j in range(n)) - vector_b[i]) for i in range(n))
    return {"solution": [round(v, 10) for v in x], "max_residual": max_res}


# ---- 4. Geometry & Spatial ----


def polygon_metrics(vertices: Sequence[Sequence[float]]) -> dict[str, Any]:
    """Shoelace area, perimeter, centroid, and bounding box of a 2D simple polygon."""
    if len(vertices) < 3:
        raise ValueError("Polygon requires at least 3 vertices")
    pts = [(float(p[0]), float(p[1])) for p in vertices]
    area2 = 0.0
    cx = 0.0
    cy = 0.0
    perim = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
        perim += math.hypot(x1 - x0, y1 - y0)
    area = abs(area2) / 2.0
    if area == 0.0:
        raise ValueError("Degenerate zero-area polygon")
    centroid = (cx / (3.0 * area2), cy / (3.0 * area2))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return {
        "area": round(area, 6),
        "perimeter": round(perim, 6),
        "centroid": [round(centroid[0], 6), round(centroid[1], 6)],
        "bbox": {"min": [min(xs), min(ys)], "max": [max(xs), max(ys)]},
    }


# ---- 5. Engineering Materials (REFERENCE-ONLY provenance!) ----

REFERENCE_MATERIALS: dict[str, dict[str, Any]] = {
    "steel_a992": {"fy_mpa": 345.0, "fu_mpa": 450.0, "e_gpa": 200.0, "density_kg_m3": 7850.0, "source": "ASTM A992 nominal", "status": "reference"},
    "steel_a36": {"fy_mpa": 250.0, "fu_mpa": 400.0, "e_gpa": 200.0, "density_kg_m3": 7850.0, "source": "ASTM A36 nominal", "status": "reference"},
    "concrete_normal": {"fc_mpa": 28.0, "e_gpa": 24.9, "density_kg_m3": 2400.0, "source": "ACI 318 nominal 4000 psi class", "status": "reference"},
    "copper_conductor": {"resistivity_ohm_m_20c": 1.724e-8, "temp_coeff_per_k": 0.00393, "density_kg_m3": 8960.0, "source": "IACS annealed copper nominal", "status": "reference"},
    "aluminum_conductor": {"resistivity_ohm_m_20c": 2.826e-8, "temp_coeff_per_k": 0.00403, "density_kg_m3": 2700.0, "source": "ASTM B231 EC aluminum nominal", "status": "reference"},
    "water_20c": {"density_kg_m3": 998.2, "cp_kj_kgk": 4.182, "kinematic_viscosity_m2_s": 1.004e-6, "source": "Standard liquid water 20C nominal", "status": "reference"},
    "air_20c_sea_level": {"density_kg_m3": 1.204, "cp_kj_kgk": 1.005, "kinematic_viscosity_m2_s": 1.516e-5, "source": "Standard dry air 20C sea level nominal", "status": "reference"},
}


def material_lookup(material_id: str) -> dict[str, Any]:
    key = material_id.strip().lower()
    if key not in REFERENCE_MATERIALS:
        return {
            "status": "unknown",
            "material_id": material_id,
            "reason": "Material not in bundled reference catalog. Do not fabricate project-specific or geotechnical properties.",
        }
    return {"status": "reference", "material_id": key, "properties": dict(REFERENCE_MATERIALS[key]),
            "warning": "Reference nominal value only; confirm against project specifications/submittals."}


# ---- 10. Document Processing ----


def inspect_document_text(text: str, required_sections: Sequence[str] | None = None) -> dict[str, Any]:
    headings = [line.strip() for line in text.splitlines() if re.match(r"^#{1,6}\s+", line.strip())]
    lower = text.lower()
    missing = [sec for sec in (required_sections or []) if sec.lower() not in lower]
    return {
        "char_count": len(text),
        "word_count": len(text.split()),
        "line_count": len(text.splitlines()),
        "headings": headings[:50],
        "missing_sections": missing,
        "status": "passed" if not missing and len(text.strip()) > 0 else "failed",
    }


# ---- 11. Spreadsheet Processing ----

FORMULA_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def inspect_csv_text(csv_text: str) -> dict[str, Any]:
    reader = csv.reader(io.StringIO(csv_text))
    rows = list(reader)
    errors = []
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row):
            for tok in FORMULA_ERRORS:
                if tok in cell:
                    errors.append({"row": r_idx + 1, "col": c_idx + 1, "token": tok, "cell": cell[:80]})
    return {
        "row_count": len(rows),
        "column_count": max((len(r) for r in rows), default=0),
        "headers": rows[0] if rows else [],
        "formula_errors": errors,
        "status": "passed" if rows and not errors else "failed",
    }


def inspect_xlsx_b64(content_b64: str) -> dict[str, Any]:
    import openpyxl

    raw = base64.b64decode(content_b64)
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=False)
    wb_val = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    sheets = []
    errors = []
    for name in wb.sheetnames:
        ws = wb[name]
        wsv = wb_val[name]
        formula_count = 0
        for row in ws.iter_rows(values_only=False):
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    formula_count += 1
                cached = wsv[cell.coordinate].value
                for val in (cell.value, cached):
                    if isinstance(val, str):
                        for tok in FORMULA_ERRORS:
                            if tok in val:
                                errors.append({"sheet": name, "cell": cell.coordinate, "token": tok})
        sheets.append({"name": name, "rows": ws.max_row, "cols": ws.max_column, "formulas": formula_count})
    return {"sheets": sheets, "formula_errors": errors, "status": "passed" if sheets and not errors else "failed"}


# ---- 12. CAD / BIM Metadata ----

_IFC_ENTITY_RE = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\(", re.M)
_IFC_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.I)
_IFC_REF_RE = re.compile(r"#(\d+)")
_STEP_DEF_START_RE = re.compile(r"#\d+\s*=")
_STEP_STR_TERMINATORS = frozenset(",);\r\n\t ")


def _lex_step_data(data_block: str) -> tuple[list[tuple[int, str]], str, list[str]]:
    """Lex STEP DATA block into statements while stripping comments and handling multi-line entities."""
    statements: list[tuple[int, str]] = []
    errors: list[str] = []
    clean_chars: list[str] = []
    buf: list[str] = []
    start_line = 1
    line_no = 1
    paren_depth = 0
    in_quote = False
    in_comment = False
    n = len(data_block)
    i = 0

    def _add_error(msg: str) -> None:
        if len(errors) < 5:
            errors.append(msg)

    def _flush() -> None:
        nonlocal buf, paren_depth
        stmt = " ".join("".join(buf).split())
        if stmt:
            statements.append((start_line, stmt))
        buf = []
        paren_depth = 0

    while i < n:
        ch = data_block[i]
        if in_comment:
            if ch == "*" and i + 1 < n and data_block[i + 1] == "/":
                in_comment = False
                clean_chars.append(" ")
                if buf:
                    buf.append(" ")
                i += 2
                continue
            if ch == "\n":
                line_no += 1
                clean_chars.append("\n")
            i += 1
            continue

        if in_quote:
            if ch == "'":
                if i + 1 < n and data_block[i + 1] == "'":
                    buf.append("''")
                    clean_chars.append("''")
                    i += 2
                    continue
                if i > 0 and data_block[i - 1] == "\\" and i + 1 < n and data_block[i + 1] not in _STEP_STR_TERMINATORS:
                    _add_error(f"DATA line {start_line}: invalid STEP backslash-escaped quote")
                in_quote = False
            elif ch == "\n":
                line_no += 1
            buf.append(ch)
            clean_chars.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < n and data_block[i + 1] == "*":
            in_comment = True
            clean_chars.append(" ")
            if buf:
                buf.append(" ")
            i += 2
            continue
        if ch == "'":
            if not buf:
                start_line = line_no
            in_quote = True
            buf.append(ch)
            clean_chars.append(ch)
            i += 1
            continue
        if ch == ";":
            clean_chars.append(ch)
            if buf:
                buf.append(ch)
                _flush()
            i += 1
            continue
        if ch == "#" and paren_depth == 0 and buf and _STEP_DEF_START_RE.match(data_block, i):
            prev = " ".join("".join(buf).split())
            if prev.startswith("#"):
                _add_error(f"DATA line {start_line}: missing trailing semicolon")
            _flush()
        if ch == "(":
            paren_depth += 1
        elif ch == ")" and paren_depth > 0:
            paren_depth -= 1
        elif ch == "\n":
            line_no += 1
        clean_chars.append(ch)
        if not buf:
            if ch.isspace():
                i += 1
                continue
            start_line = line_no
        buf.append(" " if ch.isspace() else ch)
        i += 1

    if in_comment:
        _add_error("DATA: unclosed block comment")
    if in_quote:
        _add_error(f"DATA line {start_line}: unclosed single quote")
    if buf:
        joined = " ".join("".join(buf).split())
        if joined.startswith("#"):
            _add_error(f"DATA line {start_line}: missing trailing semicolon")
            statements.append((start_line, joined))
    return statements, "".join(clean_chars), errors


def inspect_ifc_step(ifc_text: str) -> dict[str, Any]:
    has_header = "ISO-10303-21;" in ifc_text and "HEADER;" in ifc_text and "DATA;" in ifc_text and "END-ISO-10303-21;" in ifc_text
    schema_m = _IFC_SCHEMA_RE.search(ifc_text)
    entities: list[str] = []
    defined_ids: set[str] = set()
    dup_ids: list[str] = []
    data_start = ifc_text.find("DATA;")
    data_end = ifc_text.find("ENDSEC;", data_start) if data_start >= 0 else -1
    data_block = ifc_text[data_start + 5:data_end] if data_start >= 0 and data_end > data_start else ""
    statements, clean_data_block, syntax_errors = _lex_step_data(data_block)
    for line_no, stmt in statements:
        if not stmt.startswith("#"):
            continue
        em = re.match(r"^#(\d+)\s*=\s*(?:([A-Z0-9_]+)\s*\(|\()", stmt)
        if not em:
            if len(syntax_errors) < 5:
                syntax_errors.append(f"DATA line {line_no}: malformed entity")
            continue
        eid = em.group(1)
        etype = em.group(2) or "COMPLEX_ENTITY"
        if eid in defined_ids:
            dup_ids.append(eid)
        defined_ids.add(eid)
        entities.append(etype)
        if '\\"' in stmt and len(syntax_errors) < 5:
            syntax_errors.append(f"#{eid}: invalid STEP backslash-escaped quote")
        if stmt.count("'") % 2 != 0 and len(syntax_errors) < 5:
            syntax_errors.append(f"#{eid}: unbalanced single quote")
        # Ignore parens inside single-quoted STEP strings when checking balance.
        unquoted = re.sub(r"'(?:''|[^'])*'", "''", stmt)
        if unquoted.count("(") != unquoted.count(")") and len(syntax_errors) < 5:
            syntax_errors.append(f"#{eid}: unbalanced parentheses")
    if dup_ids and len(syntax_errors) < 5:
        syntax_errors.append(f"duplicate entity ID(s): #{', #'.join(dup_ids[:4])}")
    if defined_ids:
        unquoted_data = re.sub(r"'(?:''|[^'])*'", "''", clean_data_block)
        referenced_ids = set(_IFC_REF_RE.findall(unquoted_data))
        dangling = sorted(referenced_ids - defined_ids, key=int)
        if dangling and len(syntax_errors) < 5:
            syntax_errors.append(f"dangling reference(s): #{', #'.join(dangling[:4])}")
    counts: dict[str, int] = {}
    for ent in entities:
        counts[ent] = counts.get(ent, 0) + 1
    guids = re.findall(r"'([0-9A-Za-z_$]{22})'", ifc_text)
    dup_guids = len(guids) - len(set(guids))
    ok = has_header and bool(schema_m) and len(entities) > 0 and dup_guids == 0 and not syntax_errors
    return {
        "valid_step_envelope": has_header,
        "schema": schema_m.group(1) if schema_m else None,
        "entity_count": len(entities),
        "entity_types": dict(sorted(counts.items())),
        "guid_count": len(guids),
        "duplicate_guid_count": dup_guids,
        "syntax_errors": syntax_errors,
        "status": "passed" if ok else "failed",
    }


def inspect_dxf_text(dxf_text: str) -> dict[str, Any]:
    lines = [l.strip() for l in dxf_text.splitlines()]
    layers: set[str] = set()
    entities: dict[str, int] = {}
    in_entities = False
    in_tables = False
    version = None
    i = 0
    while i + 1 < len(lines):
        code, val = lines[i], lines[i + 1]
        if code == "2" and val == "ENTITIES":
            in_entities, in_tables = True, False
        elif code == "2" and val == "TABLES":
            in_tables, in_entities = True, False
        elif code == "0" and val == "ENDSEC":
            in_entities = False
            in_tables = False
        elif code == "9" and val == "$ACADVER" and i + 3 < len(lines):
            version = lines[i + 3]
        elif in_entities and code == "0":
            entities[val] = entities.get(val, 0) + 1
        elif in_tables and code == "2" and i >= 2 and lines[i - 2] == "0" and lines[i - 1] == "LAYER":
            layers.add(val)
        i += 2
    return {
        "version": version,
        "layers": sorted(layers),
        "entity_counts": dict(sorted(entities.items())),
        "total_entities": sum(entities.values()),
        "status": "passed" if ("EOF" in lines and (entities or layers)) else "failed",
    }


# ---- 13. Engineering Planning (CPM) ----


def critical_path_schedule(tasks: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute Critical Path Method (ES, EF, LS, LF, total float, critical path)."""
    if not tasks:
        raise ValueError("Task list cannot be empty")
    by_id: dict[str, dict[str, Any]] = {}
    for t in tasks:
        tid = str(t["id"])
        if tid in by_id:
            raise ValueError(f"Duplicate task id: {tid}")
        dur = float(t["duration"])
        if dur < 0:
            raise ValueError(f"Negative duration on {tid}")
        by_id[tid] = {"id": tid, "duration": dur, "deps": list(t.get("depends_on") or [])}
    for t in by_id.values():
        for d in t["deps"]:
            if d not in by_id:
                raise ValueError(f"Task {t['id']} references missing predecessor {d}")
    # Topological sort with cycle detection
    visited: set[str] = set()
    visiting: set[str] = set()
    topo: list[str] = []

    def dfs(nid: str) -> None:
        if nid in visiting:
            raise ValueError(f"Schedule dependency cycle involving {nid}")
        if nid in visited:
            return
        visiting.add(nid)
        for d in by_id[nid]["deps"]:
            dfs(d)
        visiting.remove(nid)
        visited.add(nid)
        topo.append(nid)

    for nid in sorted(by_id):
        dfs(nid)
    es: dict[str, float] = {}
    ef: dict[str, float] = {}
    succ: dict[str, list[str]] = {nid: [] for nid in by_id}
    for nid in topo:
        es[nid] = max((ef[d] for d in by_id[nid]["deps"]), default=0.0)
        ef[nid] = es[nid] + by_id[nid]["duration"]
        for d in by_id[nid]["deps"]:
            succ[d].append(nid)
    project_duration = max(ef.values(), default=0.0)
    ls: dict[str, float] = {}
    lf: dict[str, float] = {}
    for nid in reversed(topo):
        lf[nid] = min((ls[s] for s in succ[nid]), default=project_duration)
        ls[nid] = lf[nid] - by_id[nid]["duration"]
    schedule = {}
    critical_path = []
    for nid in topo:
        flt = round(ls[nid] - es[nid], 6)
        is_crit = abs(flt) < 1e-6
        if is_crit:
            critical_path.append(nid)
        schedule[nid] = {
            "duration": by_id[nid]["duration"],
            "es": round(es[nid], 4),
            "ef": round(ef[nid], 4),
            "ls": round(ls[nid], 4),
            "lf": round(lf[nid], 4),
            "total_float": flt,
            "critical": is_crit,
        }
    return {
        "status": "passed",
        "project_duration": round(project_duration, 4),
        "critical_path": critical_path,
        "tasks": schedule,
    }


# ---- 14. Verification helpers ----


def verify_conservation_balance(
    name: str,
    inputs: Sequence[float],
    outputs: Sequence[float],
    storage_delta: float = 0.0,
    unit: str = "",
    rel_tol: float = 1e-3,
) -> dict[str, Any]:
    return common_ev.check_conservation(name, inputs, outputs, storage_delta=storage_delta, unit=unit, rel_tol=rel_tol).to_dict()


# Re-exports for catalog handlers (keeping handlers mapped cleanly to engineering modules)
mech_cooling_plant = mech_calc.cooling_plant_sizing
mech_tower_balance = mech_calc.cooling_tower_water_balance
mech_aabb_clearance = mech_calc.aabb_clearance_check
mech_flush_check = mech_calc.pipe_flushing_velocity_check
mech_pump_power = mech_calc.pump_power_kw
mech_lcc = common_ev.life_cycle_cost
mech_psychrometrics = mech_calc.moist_air_psychrometrics
mech_pipe_diameter = mech_calc.pipe_diameter_for_velocity
elec_load_summary = elec_calc.electrical_load_summary
elec_voltage_drop = elec_calc.voltage_drop_check
elec_dc_vdrop = elec_calc.dc_voltage_drop_check
elec_tx_fault = elec_calc.transformer_secondary_fault_ka
elec_der_vrise = lambda p_kw, q_kvar, r_ohm, x_ohm, voltage_ll_v: {"voltage_rise_pct": elec_calc.der_voltage_rise_pct(p_kw, q_kvar, r_ohm, x_ohm, voltage_ll_v)}
elec_cable_size = elec_calc.cable_sizing_check
elec_breaker_check = elec_calc.breaker_rating_check
elec_feeder_hosting = elec_calc.feeder_hosting_check
elec_bom_reconcile = elec_calc.reconcile_bom
elec_redundancy = elec_calc.redundancy_availability
civil_site_coverage = civil_calc.site_coverage_check
civil_earthworks_grid = civil_calc.earthworks_grid_cut_fill
civil_spillway_check = civil_calc.emergency_spillway_check
civil_normal_depth = civil_calc.mannings_normal_depth
civil_retaining_wall = civil_calc.retaining_wall_stability
civil_bearing_capacity = civil_calc.terzaghi_bearing_capacity
civil_consolidation = civil_calc.consolidation_settlement_clay
civil_rankine = civil_calc.rankine_earth_pressure
civil_compaction = civil_calc.proctor_compaction_acceptance
civil_cost_audit = civil_calc.audit_cost_estimate
struct_lrfd = struct_calc.lrfd_combinations
struct_asd = struct_calc.asd_combinations
struct_diaphragm = struct_calc.diaphragm_shear_analysis
struct_collector = struct_calc.diaphragm_collector_force
struct_footing_shear = struct_calc.footing_shear_checks
struct_roof_deck = struct_calc.check_roof_deck_option
struct_beam = struct_calc.beam_bending_shear_check
struct_buckling = struct_calc.euler_buckling_check
struct_bolts = struct_calc.bolt_connection_check
