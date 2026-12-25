# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""General-purpose civil, site, earthworks, drainage, geotechnical, and cost checks.

Missing geotechnical or environmental inputs are explicitly flagged as `uncertain`
rather than fabricated.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from engineering.common.evidence import REVIEW_DISCLAIMER, VerificationCheck

GAMMA_WATER_KN_M3 = 9.81


def site_coverage_check(
    site_area_m2: float,
    building_footprint_m2: float,
    *,
    paved_area_m2: float = 0.0,
    total_floor_area_m2: float | None = None,
    max_lot_coverage: float | None = None,
    max_impervious_fraction: float | None = None,
    max_far: float | None = None,
) -> dict[str, Any]:
    if site_area_m2 <= 0 or building_footprint_m2 < 0 or paved_area_m2 < 0:
        raise ValueError("Invalid site area parameters")
    coverage = building_footprint_m2 / site_area_m2
    impervious = (building_footprint_m2 + paved_area_m2) / site_area_m2
    far = (total_floor_area_m2 / site_area_m2) if total_floor_area_m2 is not None else None
    checks: list[VerificationCheck] = []
    if max_lot_coverage is not None:
        ok = coverage <= max_lot_coverage
        checks.append(VerificationCheck("site:coverage", "physical", "passed" if ok else "failed",
                                        f"Lot coverage {coverage:.3f} vs max {max_lot_coverage:.3f}", True, max_lot_coverage, round(coverage, 4)))
    if max_impervious_fraction is not None:
        ok = impervious <= max_impervious_fraction
        checks.append(VerificationCheck("site:impervious", "physical", "passed" if ok else "failed",
                                        f"Impervious fraction {impervious:.3f} vs max {max_impervious_fraction:.3f}", True, max_impervious_fraction, round(impervious, 4)))
    if max_far is not None:
        if far is None:
            checks.append(VerificationCheck("site:far", "physical", "uncertain", "total_floor_area_m2 missing for FAR check", True))
        else:
            ok = far <= max_far
            checks.append(VerificationCheck("site:far", "physical", "passed" if ok else "failed",
                                            f"FAR {far:.3f} vs max {max_far:.3f}", True, max_far, round(far, 4)))
    return {
        "lot_coverage": round(coverage, 4),
        "impervious_fraction": round(impervious, 4),
        "far": round(far, 4) if far is not None else None,
        "status": "failed" if any(c.status == "failed" for c in checks) else ("uncertain" if any(c.status == "uncertain" for c in checks) else "passed"),
        "checks": [c.to_dict() for c in checks],
    }


def earthworks_average_end_area(stations_m_and_area_m2: Sequence[tuple[float, float]]) -> float:
    """Compute volume (m^3) from ordered `(station_m, area_m2)` pairs."""
    if len(stations_m_and_area_m2) < 2:
        raise ValueError("Need at least two cross-section stations")
    vol = 0.0
    for (s0, a0), (s1, a1) in zip(stations_m_and_area_m2, stations_m_and_area_m2[1:]):
        if s1 <= s0 or a0 < 0 or a1 < 0:
            raise ValueError("Stations must strictly increase with non-negative areas")
        vol += 0.5 * (a0 + a1) * (s1 - s0)
    return round(vol, 4)


def earthworks_prismoidal(a1_m2: float, am_m2: float, a2_m2: float, length_m: float) -> float:
    if length_m <= 0 or a1_m2 < 0 or am_m2 < 0 or a2_m2 < 0:
        raise ValueError("Invalid prismoidal earthworks inputs")
    return (length_m / 6.0) * (a1_m2 + 4.0 * am_m2 + a2_m2)


def earthworks_grid_cut_fill(
    existing_elev_m: Sequence[float],
    design_elev_m: Sequence[float],
    cell_area_m2: float,
    *,
    swell_factor: float = 1.0,
    shrinkage_factor: float = 1.0,
) -> dict[str, float]:
    """Grid-delta cut/fill balance. Positive `(existing - design)` is cut."""
    if len(existing_elev_m) != len(design_elev_m) or not existing_elev_m or cell_area_m2 <= 0:
        raise ValueError("Mismatched or empty elevation grids")
    cut = 0.0
    fill = 0.0
    for eg, fg in zip(existing_elev_m, design_elev_m):
        diff = eg - fg
        if diff >= 0:
            cut += diff * cell_area_m2
        else:
            fill += (-diff) * cell_area_m2
    compacted_from_cut = cut * shrinkage_factor
    loose_cut = cut * swell_factor
    net = compacted_from_cut - fill
    return {
        "cut_bank_m3": round(cut, 3),
        "cut_loose_m3": round(loose_cut, 3),
        "fill_compacted_m3": round(fill, 3),
        "available_compacted_cut_m3": round(compacted_from_cut, 3),
        "net_balance_m3": round(net, 3),  # positive = export excess; negative = import borrow
    }


def slope_check(
    elev_start_m: float,
    elev_end_m: float,
    run_m: float,
    *,
    min_slope_pct: float | None = None,
    max_slope_pct: float | None = None,
) -> dict[str, Any]:
    if run_m <= 0:
        raise ValueError("Horizontal run must be positive")
    slope_pct = abs(elev_end_m - elev_start_m) / run_m * 100.0
    violations = []
    if min_slope_pct is not None and slope_pct < min_slope_pct:
        violations.append(f"slope {slope_pct:.2f}% < min {min_slope_pct:.2f}%")
    if max_slope_pct is not None and slope_pct > max_slope_pct:
        violations.append(f"slope {slope_pct:.2f}% > max {max_slope_pct:.2f}%")
    return {"slope_pct": round(slope_pct, 4), "status": "passed" if not violations else "failed", "violations": violations}


def rational_runoff_m3_s(runoff_coeff: float, intensity_mm_h: float, area_ha: float) -> float:
    """Rational method `Q = C * i * A / 360` in m^3/s (SI)."""
    if not 0.0 <= runoff_coeff <= 1.0 or intensity_mm_h < 0 or area_ha < 0:
        raise ValueError("Invalid rational method inputs")
    return (runoff_coeff * intensity_mm_h * area_ha) / 360.0


def mannings_open_channel_m3_s(n_manning: float, area_m2: float, wetted_perimeter_m: float, slope: float) -> dict[str, float]:
    if n_manning <= 0 or area_m2 <= 0 or wetted_perimeter_m <= 0 or slope <= 0:
        raise ValueError("Invalid Manning's equation inputs")
    r_h = area_m2 / wetted_perimeter_m
    v = (1.0 / n_manning) * (r_h ** (2.0 / 3.0)) * math.sqrt(slope)
    return {"velocity_m_s": round(v, 4), "flow_m3_s": round(v * area_m2, 4), "hydraulic_radius_m": round(r_h, 4)}


def broad_crested_weir_flow_m3_s(cd: float, crest_length_m: float, head_m: float) -> float:
    """SI broad-crested weir `Q = Cd * L * H^(3/2)` (typical Cd ~ 1.4-1.7 in SI)."""
    if cd <= 0 or crest_length_m <= 0 or head_m < 0:
        raise ValueError("Invalid weir parameters")
    return cd * crest_length_m * (head_m ** 1.5)


def emergency_spillway_check(
    design_flow_m3_s: float,
    crest_length_m: float,
    crest_elev_m: float,
    top_of_embankment_elev_m: float,
    *,
    required_freeboard_m: float = 0.3,
    cd: float = 1.65,
) -> dict[str, Any]:
    """Check whether drawn emergency spillway passes design storm with required freeboard."""
    if crest_length_m <= 0 or design_flow_m3_s < 0 or cd <= 0:
        raise ValueError("Invalid spillway parameters")
    max_head_m = top_of_embankment_elev_m - required_freeboard_m - crest_elev_m
    if max_head_m <= 0:
        return {
            "status": "failed",
            "reason": "Crest plus required freeboard meets or exceeds top of embankment",
            "max_allowable_head_m": round(max_head_m, 4),
            "required_head_m": None,
            "capacity_m3_s": 0.0,
        }
    cap_q = broad_crested_weir_flow_m3_s(cd, crest_length_m, max_head_m)
    req_head_m = (design_flow_m3_s / (cd * crest_length_m)) ** (2.0 / 3.0)
    actual_freeboard_m = top_of_embankment_elev_m - (crest_elev_m + req_head_m)
    ok = cap_q >= design_flow_m3_s and actual_freeboard_m >= required_freeboard_m
    return {
        "status": "passed" if ok else "failed",
        "capacity_m3_s": round(cap_q, 4),
        "design_flow_m3_s": design_flow_m3_s,
        "required_head_m": round(req_head_m, 4),
        "max_allowable_head_m": round(max_head_m, 4),
        "actual_freeboard_m": round(actual_freeboard_m, 4),
        "required_freeboard_m": required_freeboard_m,
    }


def terzaghi_bearing_capacity(
    *,
    cohesion_kpa: float | None,
    phi_deg: float | None,
    unit_weight_kn_m3: float | None,
    depth_m: float,
    width_m: float,
    applied_pressure_kpa: float | None = None,
    shape: str = "strip",
    fs_required: float = 3.0,
) -> dict[str, Any]:
    """Terzaghi ultimate & allowable bearing capacity; returns uncertain if soil params missing."""
    missing = [
        name
        for name, val in [
            ("cohesion_kpa", cohesion_kpa),
            ("phi_deg", phi_deg),
            ("unit_weight_kn_m3", unit_weight_kn_m3),
        ]
        if val is None
    ]
    if missing:
        return {
            "status": "uncertain",
            "missing_inputs": missing,
            "reason": f"Missing geotechnical input(s): {', '.join(missing)}. Refusing to invent soil properties.",
        }
    if depth_m < 0 or width_m <= 0 or not 0.0 <= phi_deg < 50.0 or unit_weight_kn_m3 <= 0 or cohesion_kpa < 0:
        raise ValueError("Invalid Terzaghi bearing capacity parameters")
    phi = math.radians(phi_deg)
    if phi_deg == 0.0:
        nc, nq, ng = 5.7, 1.0, 0.0
    else:
        a = math.exp((0.75 * math.pi - phi / 2.0) * math.tan(phi))
        nq = (a**2) / (2.0 * (math.cos(math.radians(45.0) + phi / 2.0) ** 2))
        nc = (nq - 1.0) / math.tan(phi)
        ng = 2.0 * (nq + 1.0) * math.tan(phi)  # Vesic/standard approximation
    sc, sg = {"strip": (1.0, 0.5), "square": (1.3, 0.4), "circle": (1.3, 0.3)}.get(shape, (1.0, 0.5))
    q_eff = unit_weight_kn_m3 * depth_m
    q_ult = sc * cohesion_kpa * nc + q_eff * nq + sg * unit_weight_kn_m3 * width_m * ng
    q_allow = q_ult / fs_required
    status = "uncertain" if applied_pressure_kpa is None else ("passed" if applied_pressure_kpa <= q_allow else "failed")
    return {
        "status": status,
        "Nc": round(nc, 3),
        "Nq": round(nq, 3),
        "Ngamma": round(ng, 3),
        "q_ult_kpa": round(q_ult, 2),
        "q_allow_kpa": round(q_allow, 2),
        "fs_required": fs_required,
        "applied_pressure_kpa": applied_pressure_kpa,
        "fs_actual": round(q_ult / applied_pressure_kpa, 3) if applied_pressure_kpa and applied_pressure_kpa > 0 else None,
        "note": REVIEW_DISCLAIMER,
    }


def consolidation_settlement_clay(
    layers: Sequence[dict[str, Any]],
    *,
    allowable_settlement_mm: float = 25.0,
) -> dict[str, Any]:
    """1D primary consolidation settlement in clay layers.

    Each layer needs: `thickness_m`, `e0`, `sigma0_eff_kpa`, `delta_sigma_kpa`, `Cc`,
    and optionally `sigma_p_kpa` and `Cr` for overconsolidated clay.
    Flags missing parameters as `uncertain` instead of fabricating defaults.
    """
    total_mm = 0.0
    layer_results = []
    missing_any = False
    for idx, lyr in enumerate(layers):
        req = ("thickness_m", "e0", "sigma0_eff_kpa", "delta_sigma_kpa", "Cc")
        missing = [k for k in req if lyr.get(k) is None]
        if missing:
            missing_any = True
            layer_results.append({"layer": idx + 1, "status": "uncertain", "missing_inputs": missing})
            continue
        h = float(lyr["thickness_m"])
        e0 = float(lyr["e0"])
        s0 = float(lyr["sigma0_eff_kpa"])
        ds = float(lyr["delta_sigma_kpa"])
        cc = float(lyr["Cc"])
        sp = lyr.get("sigma_p_kpa")
        cr = lyr.get("Cr")
        if h <= 0 or e0 <= 0 or s0 <= 0 or ds < 0 or cc < 0:
            raise ValueError(f"Invalid consolidation layer {idx + 1}")
        sf = s0 + ds
        if sp is None or sp <= s0:
            sc_m = (h / (1.0 + e0)) * cc * math.log10(sf / s0)
            case = "normally_consolidated"
        elif cr is None:
            missing_any = True
            layer_results.append({"layer": idx + 1, "status": "uncertain", "missing_inputs": ["Cr"]})
            continue
        elif sf <= sp:
            sc_m = (h / (1.0 + e0)) * float(cr) * math.log10(sf / s0)
            case = "overconsolidated_below_pc"
        else:
            sc_m = (h / (1.0 + e0)) * (float(cr) * math.log10(float(sp) / s0) + cc * math.log10(sf / float(sp)))
            case = "overconsolidated_exceeding_pc"
        sc_mm = sc_m * 1000.0
        total_mm += sc_mm
        layer_results.append({"layer": idx + 1, "case": case, "settlement_mm": round(sc_mm, 3), "status": "computed"})
    if missing_any:
        return {
            "status": "uncertain",
            "partial_settlement_mm": round(total_mm, 3),
            "allowable_settlement_mm": allowable_settlement_mm,
            "layers": layer_results,
            "reason": "One or more clay layers are missing required consolidation parameters.",
        }
    return {
        "status": "passed" if total_mm <= allowable_settlement_mm else "failed",
        "total_settlement_mm": round(total_mm, 3),
        "allowable_settlement_mm": allowable_settlement_mm,
        "layers": layer_results,
        "note": REVIEW_DISCLAIMER,
    }


def rankine_earth_pressure(
    phi_deg: float,
    unit_weight_kn_m3: float,
    retained_height_m: float,
    *,
    surcharge_kpa: float = 0.0,
    water_depth_from_top_m: float | None = None,
) -> dict[str, Any]:
    """Rankine active/passive coefficients and lateral thrust on excavation shoring."""
    if not 0.0 < phi_deg < 50.0 or unit_weight_kn_m3 <= 0 or retained_height_m <= 0 or surcharge_kpa < 0:
        raise ValueError("Invalid Rankine earth pressure inputs")
    phi = math.radians(phi_deg)
    ka = (1.0 - math.sin(phi)) / (1.0 + math.sin(phi))
    kp = (1.0 + math.sin(phi)) / (1.0 - math.sin(phi))
    force_surcharge = ka * surcharge_kpa * retained_height_m
    if water_depth_from_top_m is None or water_depth_from_top_m >= retained_height_m:
        force_soil = 0.5 * ka * unit_weight_kn_m3 * (retained_height_m**2)
        force_water = 0.0
    else:
        zw = max(0.0, water_depth_from_top_m)
        hw = retained_height_m - zw
        eff_g = max(0.0, unit_weight_kn_m3 - GAMMA_WATER_KN_M3)
        p_at_wt = ka * unit_weight_kn_m3 * zw
        force_soil = 0.5 * p_at_wt * zw + p_at_wt * hw + 0.5 * ka * eff_g * (hw**2)
        force_water = 0.5 * GAMMA_WATER_KN_M3 * (hw**2)
    return {
        "Ka": round(ka, 4),
        "Kp": round(kp, 4),
        "soil_thrust_kn_m": round(force_soil, 3),
        "surcharge_thrust_kn_m": round(force_surcharge, 3),
        "hydrostatic_thrust_kn_m": round(force_water, 3),
        "total_active_thrust_kn_m": round(force_soil + force_surcharge + force_water, 3),
    }


def proctor_compaction_acceptance(
    tests: Sequence[dict[str, Any]],
    *,
    min_compaction_pct: float = 95.0,
    moisture_tol_pct: float = 2.0,
) -> dict[str, Any]:
    """Evaluate field density/moisture test logs against Proctor specification."""
    if not tests:
        return {"status": "uncertain", "reason": "No field compaction test records provided."}
    failed = []
    uncertain = []
    values = []
    for i, t in enumerate(tests):
        tid = t.get("id", f"test-{i + 1}")
        comp = t.get("compaction_pct")
        if comp is None:
            uncertain.append({"id": tid, "reason": "missing compaction_pct"})
            continue
        values.append(float(comp))
        if float(comp) < min_compaction_pct:
            failed.append({"id": tid, "reason": f"compaction {comp}% < {min_compaction_pct}%"})
        moist = t.get("moisture_pct")
        opt_m = t.get("optimum_moisture_pct")
        if moist is None or opt_m is None:
            uncertain.append({"id": tid, "reason": "missing moisture or optimum moisture"})
        elif abs(float(moist) - float(opt_m)) > moisture_tol_pct:
            failed.append({"id": tid, "reason": f"moisture {moist}% outside {opt_m}% +/- {moisture_tol_pct}%"})
    status = "failed" if failed else ("uncertain" if uncertain else "passed")
    return {
        "status": status,
        "test_count": len(tests),
        "mean_compaction_pct": round(sum(values) / len(values), 2) if values else None,
        "min_compaction_pct_observed": round(min(values), 2) if values else None,
        "failures": failed,
        "uncertain": uncertain,
    }


def audit_cost_estimate(
    line_items: Sequence[dict[str, Any]],
    *,
    stated_subtotal: float | None = None,
    contingency_pct: float = 0.0,
    stated_total: float | None = None,
    tol: float = 0.05,
) -> dict[str, Any]:
    """Audit an engineer's estimate (qty * unit_cost, subtotal, contingency, grand total)."""
    discrepancies = []
    subtotal = 0.0
    for item in line_items:
        qty = float(item["qty"])
        unit_cost = float(item["unit_cost"])
        ext = round(qty * unit_cost, 2)
        if item.get("extended_cost") is not None and abs(float(item["extended_cost"]) - ext) > tol:
            discrepancies.append({
                "id": item.get("id", item.get("description", "")),
                "type": "line_extension",
                "stated": item["extended_cost"],
                "computed": ext,
                "diff": round(float(item["extended_cost"]) - ext, 2),
            })
        subtotal += ext
    subtotal = round(subtotal, 2)
    if stated_subtotal is not None and abs(stated_subtotal - subtotal) > tol:
        discrepancies.append({"type": "subtotal", "stated": stated_subtotal, "computed": subtotal, "diff": round(stated_subtotal - subtotal, 2)})
    contingency = round(subtotal * contingency_pct / 100.0, 2)
    total = round(subtotal + contingency, 2)
    if stated_total is not None and abs(stated_total - total) > tol:
        discrepancies.append({"type": "grand_total", "stated": stated_total, "computed": total, "diff": round(stated_total - total, 2)})
    return {
        "status": "passed" if not discrepancies else "failed",
        "computed_subtotal": subtotal,
        "computed_contingency": contingency,
        "computed_total": total,
        "discrepancies": discrepancies,
    }


def mannings_normal_depth(
    flow_m3_s: float,
    n_manning: float,
    bottom_width_m: float,
    slope: float,
    *,
    side_slope_z: float = 0.0,
    max_depth_m: float = 20.0,
    tol: float = 1e-5,
) -> dict[str, float]:
    """Solve normal depth `y_n` for a rectangular (`z=0`) or trapezoidal channel by bisection."""
    if flow_m3_s <= 0 or n_manning <= 0 or bottom_width_m < 0 or slope <= 0 or side_slope_z < 0:
        raise ValueError("Invalid Manning normal depth inputs")
    if bottom_width_m == 0 and side_slope_z == 0:
        raise ValueError("Channel must have positive bottom width or side slope")

    def q_at(y: float) -> float:
        area = (bottom_width_m + side_slope_z * y) * y
        wp = bottom_width_m + 2.0 * y * math.sqrt(1.0 + side_slope_z * side_slope_z)
        return (1.0 / n_manning) * area * ((area / wp) ** (2.0 / 3.0)) * math.sqrt(slope)

    lo, hi = 1e-6, max_depth_m
    if q_at(hi) < flow_m3_s:
        raise ValueError(f"Normal depth exceeds search ceiling {max_depth_m} m")
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        qm = q_at(mid)
        if abs(qm - flow_m3_s) <= tol * max(1.0, flow_m3_s):
            area = (bottom_width_m + side_slope_z * mid) * mid
            return {
                "normal_depth_m": round(mid, 5),
                "area_m2": round(area, 4),
                "velocity_m_s": round(flow_m3_s / area, 4),
                "computed_flow_m3_s": round(qm, 5),
            }
        if qm < flow_m3_s:
            lo = mid
        else:
            hi = mid
    mid = 0.5 * (lo + hi)
    area = (bottom_width_m + side_slope_z * mid) * mid
    return {"normal_depth_m": round(mid, 5), "area_m2": round(area, 4), "velocity_m_s": round(flow_m3_s / area, 4), "computed_flow_m3_s": round(q_at(mid), 5)}


def retaining_wall_stability(
    *,
    total_vertical_kn_m: float,
    active_thrust_kn_m: float,
    driving_moment_knm_m: float,
    resisting_moment_knm_m: float,
    friction_coeff: float | None = None,
    passive_resistance_kn_m: float = 0.0,
    min_fs_overturning: float = 2.0,
    min_fs_sliding: float = 1.5,
) -> dict[str, Any]:
    """Check overturning and sliding factors of safety; missing friction returns `uncertain`."""
    if total_vertical_kn_m <= 0 or active_thrust_kn_m <= 0 or driving_moment_knm_m <= 0:
        raise ValueError("Invalid retaining wall force/moment inputs")
    fs_ot = resisting_moment_knm_m / driving_moment_knm_m
    checks = [
        VerificationCheck(
            "wall:overturning",
            "physical",
            "passed" if fs_ot >= min_fs_overturning else "failed",
            f"Overturning FOS {fs_ot:.2f} vs min {min_fs_overturning:.2f}",
            True,
            f">= {min_fs_overturning}",
            round(fs_ot, 3),
        )
    ]
    fs_sl = None
    if friction_coeff is None:
        checks.append(VerificationCheck("wall:sliding", "physical", "uncertain", "Base-soil friction coefficient missing; refusing to invent", True))
    else:
        resisting_h = total_vertical_kn_m * friction_coeff + passive_resistance_kn_m
        fs_sl = resisting_h / active_thrust_kn_m
        checks.append(
            VerificationCheck(
                "wall:sliding",
                "physical",
                "passed" if fs_sl >= min_fs_sliding else "failed",
                f"Sliding FOS {fs_sl:.2f} vs min {min_fs_sliding:.2f}",
                True,
                f">= {min_fs_sliding}",
                round(fs_sl, 3),
            )
        )
    status = "failed" if any(c.status == "failed" for c in checks) else ("uncertain" if any(c.status == "uncertain" for c in checks) else "passed")
    return {"status": status, "fs_overturning": round(fs_ot, 3), "fs_sliding": round(fs_sl, 3) if fs_sl is not None else None, "checks": [c.to_dict() for c in checks]}
