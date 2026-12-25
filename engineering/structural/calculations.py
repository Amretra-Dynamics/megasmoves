# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""General-purpose structural load, diaphragm, member, and connection checks.

DISCLAIMER: Outputs are engineering calculations for evaluation and qualified
review only. They do NOT represent regulatory certification or PE approval.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from engineering.common.evidence import REVIEW_DISCLAIMER, VerificationCheck


def lrfd_combinations(
    dead: float,
    *,
    live: float = 0.0,
    roof_live: float = 0.0,
    snow: float = 0.0,
    rain: float = 0.0,
    wind: float = 0.0,
    seismic: float = 0.0,
) -> dict[str, Any]:
    """ASCE 7 basic LRFD factored load combinations."""
    roof_max = max(roof_live, snow, rain)
    combos = {
        "1.4D": 1.4 * dead,
        "1.2D+1.6L+0.5(Lr/S/R)": 1.2 * dead + 1.6 * live + 0.5 * roof_max,
        "1.2D+1.6(Lr/S/R)+max(L,0.5W)": 1.2 * dead + 1.6 * roof_max + max(live, 0.5 * wind),
        "1.2D+1.0W+L+0.5(Lr/S/R)": 1.2 * dead + 1.0 * wind + live + 0.5 * roof_max,
        "1.2D+1.0E+L+0.2S": 1.2 * dead + 1.0 * seismic + live + 0.2 * snow,
        "0.9D+1.0W": 0.9 * dead + 1.0 * wind,
        "0.9D+1.0E": 0.9 * dead + 1.0 * seismic,
        "0.9D-1.0W_uplift": 0.9 * dead - 1.0 * wind,
        "0.9D-1.0E_uplift": 0.9 * dead - 1.0 * seismic,
    }
    gov_max = max(combos.items(), key=lambda kv: kv[1])
    gov_min = min(combos.items(), key=lambda kv: kv[1])
    return {
        "method": "LRFD",
        "combinations": {k: round(v, 4) for k, v in combos.items()},
        "governing_max": {"name": gov_max[0], "value": round(gov_max[1], 4)},
        "governing_min": {"name": gov_min[0], "value": round(gov_min[1], 4)},
        "note": REVIEW_DISCLAIMER,
    }


def asd_combinations(
    dead: float,
    *,
    live: float = 0.0,
    roof_live: float = 0.0,
    snow: float = 0.0,
    rain: float = 0.0,
    wind: float = 0.0,
    seismic: float = 0.0,
) -> dict[str, Any]:
    """ASCE 7 basic ASD load combinations."""
    roof_max = max(roof_live, snow, rain)
    combos = {
        "D": dead,
        "D+L": dead + live,
        "D+(Lr/S/R)": dead + roof_max,
        "D+0.75L+0.75(Lr/S/R)": dead + 0.75 * live + 0.75 * roof_max,
        "D+0.6W": dead + 0.6 * wind,
        "D+0.7E": dead + 0.7 * seismic,
        "D+0.75L+0.75(0.6W)+0.75(Lr/S/R)": dead + 0.75 * live + 0.45 * wind + 0.75 * roof_max,
        "0.6D+0.6W": 0.6 * dead + 0.6 * wind,
        "0.6D-0.6W_uplift": 0.6 * dead - 0.6 * wind,
        "0.6D+0.7E": 0.6 * dead + 0.7 * seismic,
    }
    gov_max = max(combos.items(), key=lambda kv: kv[1])
    gov_min = min(combos.items(), key=lambda kv: kv[1])
    return {
        "method": "ASD",
        "combinations": {k: round(v, 4) for k, v in combos.items()},
        "governing_max": {"name": gov_max[0], "value": round(gov_max[1], 4)},
        "governing_min": {"name": gov_min[0], "value": round(gov_min[1], 4)},
        "note": REVIEW_DISCLAIMER,
    }


def diaphragm_shear_analysis(
    unit_lateral_force_plf: float,
    span_ft: float,
    depth_ft: float,
    *,
    num_end_walls: int = 2,
) -> dict[str, Any]:
    """Simple-span flexible roof diaphragm shear, chord force, and wall line load."""
    if unit_lateral_force_plf < 0 or span_ft <= 0 or depth_ft <= 0 or num_end_walls < 1:
        raise ValueError("Invalid diaphragm shear inputs")
    total_shear = unit_lateral_force_plf * span_ft
    end_reaction = total_shear / num_end_walls
    unit_diaphragm_shear = end_reaction / depth_ft
    max_moment = unit_lateral_force_plf * (span_ft**2) / 8.0
    chord_force = max_moment / depth_ft
    return {
        "total_shear_lb": round(total_shear, 2),
        "wall_reaction_lb": round(end_reaction, 2),
        "unit_shear_plf": round(unit_diaphragm_shear, 2),
        "max_moment_lb_ft": round(max_moment, 2),
        "chord_force_lb": round(chord_force, 2),
        "note": REVIEW_DISCLAIMER,
    }


def wind_diaphragm_line_load_plf(net_wind_pressure_psf: float, wall_height_ft: float, *, parapet_height_ft: float = 0.0) -> float:
    """Tributary wind force per unit diaphragm length (upper half of wall + full parapet)."""
    if wall_height_ft <= 0 or parapet_height_ft < 0:
        raise ValueError("Invalid wall/parapet height")
    trib_h = 0.5 * wall_height_ft + parapet_height_ft
    return net_wind_pressure_psf * trib_h


def seismic_base_shear(
    sds: float,
    weight: float,
    *,
    r_factor: float,
    importance_factor: float = 1.0,
    cs_override: float | None = None,
) -> dict[str, float]:
    """Equivalent Lateral Force base shear `V = Cs * W` with minimum Cs floor check."""
    if sds < 0 or weight < 0 or r_factor <= 0 or importance_factor <= 0:
        raise ValueError("Invalid seismic parameters")
    cs_raw = sds / (r_factor / importance_factor)
    cs_min = max(0.044 * sds * importance_factor, 0.01)
    cs = cs_override if cs_override is not None else max(cs_raw, cs_min)
    return {
        "Cs_raw": round(cs_raw, 5),
        "Cs_min": round(cs_min, 5),
        "Cs_used": round(cs, 5),
        "base_shear": round(cs * weight, 3),
    }


def check_roof_deck_option(
    option: dict[str, Any],
    *,
    gravity_demand_psf: float,
    diaphragm_shear_demand_plf: float,
    span_ft: float,
    uplift_demand_psf: float = 0.0,
) -> dict[str, Any]:
    """Check a steel roof deck option for gravity, diaphragm shear, uplift, and span."""
    g_cap = float(option["gravity_cap_psf"])
    v_cap = float(option["diaphragm_shear_cap_plf"])
    u_cap = float(option.get("uplift_cap_psf", math.inf))
    max_span = float(option.get("max_span_ft", math.inf))
    checks = [
        VerificationCheck(
            "deck:gravity",
            "physical",
            "passed" if g_cap >= gravity_demand_psf else "failed",
            f"Gravity cap {g_cap} psf vs demand {gravity_demand_psf} psf",
            True,
            f">= {gravity_demand_psf}",
            g_cap,
            "psf",
        ),
        VerificationCheck(
            "deck:diaphragm_shear",
            "physical",
            "passed" if v_cap >= diaphragm_shear_demand_plf else "failed",
            f"Diaphragm shear cap {v_cap} plf vs demand {diaphragm_shear_demand_plf} plf",
            True,
            f">= {diaphragm_shear_demand_plf}",
            v_cap,
            "plf",
        ),
        VerificationCheck(
            "deck:span",
            "physical",
            "passed" if span_ft <= max_span else "failed",
            f"Span {span_ft} ft vs max {max_span} ft",
            True,
            f"<= {max_span}",
            span_ft,
            "ft",
        ),
    ]
    if uplift_demand_psf > 0:
        checks.append(
            VerificationCheck(
                "deck:uplift",
                "physical",
                "passed" if u_cap >= uplift_demand_psf else "failed",
                f"Uplift cap {u_cap} psf vs demand {uplift_demand_psf} psf",
                True,
                f">= {uplift_demand_psf}",
                u_cap,
                "psf",
            )
        )
    max_util = max(
        gravity_demand_psf / g_cap if g_cap > 0 else math.inf,
        diaphragm_shear_demand_plf / v_cap if v_cap > 0 else math.inf,
        (uplift_demand_psf / u_cap) if (uplift_demand_psf > 0 and u_cap > 0) else 0.0,
    )
    ok = all(c.status == "passed" for c in checks)
    return {
        "id": option.get("id", "deck"),
        "gage": option.get("gage"),
        "fastener_pattern": option.get("fastener_pattern"),
        "feasible": ok,
        "max_utilization": round(max_util, 4),
        "checks": [c.to_dict() for c in checks],
        "note": REVIEW_DISCLAIMER,
    }


def beam_bending_shear_check(
    *,
    moment_knm: float,
    shear_kn: float,
    zx_m3: float,
    fy_mpa: float,
    web_area_m2: float,
    phi_b: float = 0.9,
    phi_v: float = 0.9,
    cv: float = 1.0,
    span_m: float | None = None,
    udl_service_kn_m: float | None = None,
    inertia_m4: float | None = None,
    e_gpa: float = 200.0,
    defl_limit_ratio: float = 360.0,
) -> dict[str, Any]:
    """Check compact steel beam flexure, shear, and optional serviceability deflection."""
    if zx_m3 <= 0 or fy_mpa <= 0 or web_area_m2 <= 0:
        raise ValueError("Invalid beam section properties")
    phi_mn_knm = phi_b * (fy_mpa * 1e6) * zx_m3 / 1000.0
    phi_vn_kn = phi_v * 0.6 * (fy_mpa * 1e6) * web_area_m2 * cv / 1000.0
    flex_util = abs(moment_knm) / phi_mn_knm
    shear_util = abs(shear_kn) / phi_vn_kn
    checks = [
        VerificationCheck("beam:flexure", "physical", "passed" if flex_util <= 1.0 else "failed",
                          f"Flexure utilization {flex_util:.3f} (Mu={moment_knm} vs phiMn={phi_mn_knm:.2f} kN-m)", True, "<= 1.0", round(flex_util, 4)),
        VerificationCheck("beam:shear", "physical", "passed" if shear_util <= 1.0 else "failed",
                          f"Shear utilization {shear_util:.3f} (Vu={shear_kn} vs phiVn={phi_vn_kn:.2f} kN)", True, "<= 1.0", round(shear_util, 4)),
    ]
    defl_mm = None
    if span_m is not None and udl_service_kn_m is not None and inertia_m4 is not None and inertia_m4 > 0:
        w_n_m = udl_service_kn_m * 1000.0
        defl_m = (5.0 * w_n_m * (span_m**4)) / (384.0 * (e_gpa * 1e9) * inertia_m4)
        defl_mm = defl_m * 1000.0
        limit_mm = (span_m * 1000.0) / defl_limit_ratio
        checks.append(VerificationCheck("beam:deflection", "physical", "passed" if defl_mm <= limit_mm else "failed",
                                        f"Deflection {defl_mm:.2f} mm vs L/{defl_limit_ratio:.0f} = {limit_mm:.2f} mm", True, round(limit_mm, 2), round(defl_mm, 2), "mm"))
    return {
        "phi_mn_knm": round(phi_mn_knm, 3),
        "phi_vn_kn": round(phi_vn_kn, 3),
        "flexure_utilization": round(flex_util, 4),
        "shear_utilization": round(shear_util, 4),
        "deflection_mm": round(defl_mm, 3) if defl_mm is not None else None,
        "status": "passed" if all(c.status == "passed" for c in checks) else "failed",
        "checks": [c.to_dict() for c in checks],
        "note": REVIEW_DISCLAIMER,
    }


def euler_buckling_check(
    axial_comp_kn: float,
    k_factor: float,
    length_m: float,
    inertia_m4: float,
    area_m2: float,
    fy_mpa: float,
    *,
    e_gpa: float = 200.0,
    phi_c: float = 0.9,
) -> dict[str, Any]:
    """Column elastic/inelastic buckling check (AISC E3 form)."""
    if min(k_factor, length_m, inertia_m4, area_m2, fy_mpa, e_gpa) <= 0 or axial_comp_kn < 0:
        raise ValueError("Invalid column parameters")
    r_gyr = math.sqrt(inertia_m4 / area_m2)
    kl_r = (k_factor * length_m) / r_gyr
    fe_mpa = (math.pi**2 * (e_gpa * 1e3)) / (kl_r**2)
    if kl_r <= 4.71 * math.sqrt((e_gpa * 1e3) / fy_mpa):
        fcr_mpa = (0.658 ** (fy_mpa / fe_mpa)) * fy_mpa
    else:
        fcr_mpa = 0.877 * fe_mpa
    phi_pn_kn = phi_c * fcr_mpa * 1e6 * area_m2 / 1000.0
    util = axial_comp_kn / phi_pn_kn
    return {
        "slenderness_kl_r": round(kl_r, 2),
        "Fe_mpa": round(fe_mpa, 2),
        "Fcr_mpa": round(fcr_mpa, 2),
        "phi_pn_kn": round(phi_pn_kn, 2),
        "utilization": round(util, 4),
        "status": "passed" if util <= 1.0 else "failed",
        "note": REVIEW_DISCLAIMER,
    }


def bolt_connection_check(
    shear_demand_kn: float,
    n_bolts: int,
    bolt_shear_cap_kn: float,
    bearing_cap_per_bolt_kn: float,
    *,
    phi: float = 0.75,
) -> dict[str, Any]:
    if n_bolts < 1 or bolt_shear_cap_kn <= 0 or bearing_cap_per_bolt_kn <= 0 or shear_demand_kn < 0:
        raise ValueError("Invalid bolt connection parameters")
    gov_per_bolt = min(bolt_shear_cap_kn, bearing_cap_per_bolt_kn)
    design_cap = phi * n_bolts * gov_per_bolt
    util = shear_demand_kn / design_cap
    return {
        "governing_mode": "shear" if bolt_shear_cap_kn <= bearing_cap_per_bolt_kn else "bearing",
        "design_capacity_kn": round(design_cap, 3),
        "utilization": round(util, 4),
        "status": "passed" if util <= 1.0 else "failed",
        "note": REVIEW_DISCLAIMER,
    }


def footing_shear_checks(
    *,
    pu_kn: float | None,
    col_width_m: float | None,
    col_depth_m: float | None,
    footing_width_m: float | None,
    footing_length_m: float | None,
    eff_depth_m: float | None,
    fc_mpa: float | None,
    phi: float = 0.75,
) -> dict[str, Any]:
    """Simplified ACI 318 one-way & two-way punching shear check for concentric spread footing."""
    params = {
        "pu_kn": pu_kn,
        "col_width_m": col_width_m,
        "col_depth_m": col_depth_m,
        "footing_width_m": footing_width_m,
        "footing_length_m": footing_length_m,
        "eff_depth_m": eff_depth_m,
        "fc_mpa": fc_mpa,
    }
    missing = [k for k, v in params.items() if v is None]
    if missing:
        return {"status": "uncertain", "missing_inputs": missing, "reason": "Missing footing shear parameter(s)."}
    assert pu_kn is not None and col_width_m is not None and col_depth_m is not None
    assert footing_width_m is not None and footing_length_m is not None and eff_depth_m is not None and fc_mpa is not None
    if min(col_width_m, col_depth_m, footing_width_m, footing_length_m, eff_depth_m, fc_mpa) <= 0 or pu_kn < 0:
        raise ValueError("Invalid footing geometry or material strength")
    qu_kpa = pu_kn / (footing_width_m * footing_length_m)
    # Two-way punching shear perimeter at d/2 from column face
    c1 = col_width_m + eff_depth_m
    c2 = col_depth_m + eff_depth_m
    bo_m = 2.0 * (c1 + c2)
    vu_punch_kn = max(0.0, pu_kn - qu_kpa * (c1 * c2))
    # ACI simplified 0.33 * sqrt(f'c) MPa = 330 * sqrt(f'c) kPa
    phi_vc_punch_kn = phi * 0.33 * math.sqrt(fc_mpa) * 1000.0 * bo_m * eff_depth_m
    # One-way beam shear at distance d from column face along longer dimension
    cantilever_m = max(0.0, 0.5 * (footing_length_m - col_depth_m) - eff_depth_m)
    vu_one_way_kn = qu_kpa * footing_width_m * cantilever_m
    phi_vc_one_way_kn = phi * 0.17 * math.sqrt(fc_mpa) * 1000.0 * footing_width_m * eff_depth_m
    p_ok = vu_punch_kn <= phi_vc_punch_kn
    o_ok = vu_one_way_kn <= phi_vc_one_way_kn
    return {
        "status": "passed" if (p_ok and o_ok) else "failed",
        "qu_kpa": round(qu_kpa, 2),
        "punching": {"vu_kn": round(vu_punch_kn, 2), "phi_vc_kn": round(phi_vc_punch_kn, 2), "util": round(vu_punch_kn / phi_vc_punch_kn, 4), "status": "passed" if p_ok else "failed"},
        "one_way": {"vu_kn": round(vu_one_way_kn, 2), "phi_vc_kn": round(phi_vc_one_way_kn, 2), "util": round(vu_one_way_kn / phi_vc_one_way_kn, 4), "status": "passed" if o_ok else "failed"},
        "note": REVIEW_DISCLAIMER,
    }


def diaphragm_collector_force(unit_shear_plf: float, total_line_length_ft: float, wall_length_ft: float) -> dict[str, float]:
    """Maximum drag/collector axial force along a shear-wall line with partial-length wall."""
    if unit_shear_plf < 0 or total_line_length_ft <= 0 or not 0 < wall_length_ft <= total_line_length_ft:
        raise ValueError("Invalid collector force inputs")
    total_line_shear = unit_shear_plf * total_line_length_ft
    wall_unit_shear = total_line_shear / wall_length_ft
    non_wall_len = total_line_length_ft - wall_length_ft
    max_drag_lb = unit_shear_plf * non_wall_len
    return {
        "total_line_shear_lb": round(total_line_shear, 2),
        "wall_unit_shear_plf": round(wall_unit_shear, 2),
        "max_collector_force_lb": round(max_drag_lb, 2),
    }
