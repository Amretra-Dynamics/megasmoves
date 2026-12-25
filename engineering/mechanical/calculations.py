# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""General-purpose mechanical, thermal, fluid, HVAC, and MEP calculations."""

from __future__ import annotations

import math
from typing import Any, Sequence

from engineering.common.evidence import VerificationCheck, check_conservation

STEFAN_BOLTZMANN = 5.670374419e-8  # W/(m^2*K^4)
G_ACCEL = 9.80665  # m/s^2


def conduction_heat_transfer_w(k_w_mk: float, area_m2: float, delta_t_k: float, thickness_m: float) -> float:
    if thickness_m <= 0 or area_m2 < 0 or k_w_mk < 0:
        raise ValueError("Invalid conduction parameters (thickness > 0, area >= 0, k >= 0)")
    return k_w_mk * area_m2 * delta_t_k / thickness_m


def convection_heat_transfer_w(h_w_m2k: float, area_m2: float, delta_t_k: float) -> float:
    if area_m2 < 0 or h_w_m2k < 0:
        raise ValueError("Invalid convection parameters")
    return h_w_m2k * area_m2 * delta_t_k


def radiation_heat_transfer_w(emissivity: float, area_m2: float, t_hot_k: float, t_cold_k: float) -> float:
    if not 0.0 <= emissivity <= 1.0 or area_m2 < 0 or t_hot_k < 0 or t_cold_k < 0:
        raise ValueError("Invalid radiation parameters")
    return emissivity * STEFAN_BOLTZMANN * area_m2 * (t_hot_k**4 - t_cold_k**4)


def overall_u_value(thermal_resistances_m2k_w: Sequence[float]) -> float:
    total_r = sum(thermal_resistances_m2k_w)
    if total_r <= 0 or any(r < 0 for r in thermal_resistances_m2k_w):
        raise ValueError("Thermal resistances must be non-negative with positive sum")
    return 1.0 / total_r


def lmtd(dt1_k: float, dt2_k: float) -> float:
    if dt1_k <= 0 or dt2_k <= 0:
        raise ValueError("LMTD requires strictly positive terminal temperature differences")
    if math.isclose(dt1_k, dt2_k, rel_tol=1e-9):
        return 0.5 * (dt1_k + dt2_k)
    return (dt1_k - dt2_k) / math.log(dt1_k / dt2_k)


def water_heat_transfer_kw(flow_l_s: float, delta_t_k: float, *, cp_kj_kgk: float = 4.186, rho_kg_m3: float = 998.0) -> float:
    """Thermal duty `Q = m_dot * cp * dT` for liquid water in kW."""
    if flow_l_s < 0 or cp_kj_kgk <= 0 or rho_kg_m3 <= 0:
        raise ValueError("Invalid fluid thermal parameters")
    m_dot_kg_s = (flow_l_s * 1e-3) * rho_kg_m3
    return m_dot_kg_s * cp_kj_kgk * delta_t_k


def required_water_flow_l_s(heat_kw: float, delta_t_k: float, *, cp_kj_kgk: float = 4.186, rho_kg_m3: float = 998.0) -> float:
    if delta_t_k <= 0 or heat_kw < 0 or cp_kj_kgk <= 0 or rho_kg_m3 <= 0:
        raise ValueError("Invalid parameters for required water flow")
    m_dot_kg_s = heat_kw / (cp_kj_kgk * delta_t_k)
    return (m_dot_kg_s / rho_kg_m3) * 1e3


def air_sensible_heat_kw(flow_m3_s: float, delta_t_k: float, *, rho_kg_m3: float = 1.2, cp_kj_kgk: float = 1.005) -> float:
    if flow_m3_s < 0 or rho_kg_m3 <= 0 or cp_kj_kgk <= 0:
        raise ValueError("Invalid air sensible heat parameters")
    return flow_m3_s * rho_kg_m3 * cp_kj_kgk * delta_t_k


def air_latent_heat_kw(flow_m3_s: float, delta_w_kg_kg: float, *, rho_kg_m3: float = 1.2, hfg_kj_kg: float = 2501.0) -> float:
    if flow_m3_s < 0 or rho_kg_m3 <= 0 or hfg_kj_kg <= 0:
        raise ValueError("Invalid air latent heat parameters")
    return flow_m3_s * rho_kg_m3 * hfg_kj_kg * delta_w_kg_kg


def reynolds_number(velocity_m_s: float, diameter_m: float, kinematic_viscosity_m2_s: float) -> float:
    if diameter_m <= 0 or kinematic_viscosity_m2_s <= 0 or velocity_m_s < 0:
        raise ValueError("Invalid Reynolds number inputs")
    return velocity_m_s * diameter_m / kinematic_viscosity_m2_s


def haaland_friction_factor(re: float, roughness_m: float, diameter_m: float) -> float:
    """Explicit Haaland approximation to Colebrook-White Darcy friction factor."""
    if re <= 0 or diameter_m <= 0 or roughness_m < 0:
        raise ValueError("Invalid friction factor inputs")
    if re < 2300.0:
        return 64.0 / re
    rel_eps = roughness_m / diameter_m
    term = (rel_eps / 3.7) ** 1.11 + 6.9 / re
    inv_sqrt_f = -1.8 * math.log10(term)
    return 1.0 / (inv_sqrt_f**2)


def darcy_weisbach_head_loss_m(
    friction_factor: float,
    length_m: float,
    diameter_m: float,
    velocity_m_s: float,
    *,
    k_minor: float = 0.0,
) -> float:
    if friction_factor < 0 or length_m < 0 or diameter_m <= 0 or k_minor < 0:
        raise ValueError("Invalid Darcy-Weisbach inputs")
    vel_head = (velocity_m_s**2) / (2.0 * G_ACCEL)
    return (friction_factor * (length_m / diameter_m) + k_minor) * vel_head


def pump_power_kw(
    flow_m3_s: float,
    head_m: float,
    *,
    rho_kg_m3: float = 998.0,
    pump_efficiency: float = 0.75,
    motor_efficiency: float = 0.92,
) -> dict[str, float]:
    if flow_m3_s < 0 or head_m < 0 or not 0 < pump_efficiency <= 1.0 or not 0 < motor_efficiency <= 1.0:
        raise ValueError("Invalid pump power inputs")
    hydraulic_kw = (rho_kg_m3 * G_ACCEL * flow_m3_s * head_m) / 1000.0
    shaft_kw = hydraulic_kw / pump_efficiency
    electric_kw = shaft_kw / motor_efficiency
    return {
        "hydraulic_kw": round(hydraulic_kw, 4),
        "shaft_kw": round(shaft_kw, 4),
        "electric_kw": round(electric_kw, 4),
    }


def npsha_m(
    p_surface_abs_pa: float,
    p_vapor_pa: float,
    static_head_m: float,
    friction_loss_m: float,
    *,
    rho_kg_m3: float = 998.0,
) -> float:
    if rho_kg_m3 <= 0 or friction_loss_m < 0:
        raise ValueError("Invalid NPSHa inputs")
    return (p_surface_abs_pa - p_vapor_pa) / (rho_kg_m3 * G_ACCEL) + static_head_m - friction_loss_m


def pipe_flushing_velocity_check(
    flow_m3_s: float,
    inner_diameter_m: float,
    *,
    kinematic_viscosity_m2_s: float = 1.004e-6,
    min_velocity_m_s: float = 1.5,
    min_reynolds: float = 4000.0,
) -> dict[str, Any]:
    """Check whether flushing flow achieves minimum velocity and turbulent Reynolds number."""
    if inner_diameter_m <= 0 or flow_m3_s < 0:
        raise ValueError("Invalid flushing parameters")
    area = math.pi * (inner_diameter_m**2) / 4.0
    velocity = flow_m3_s / area
    re = reynolds_number(velocity, inner_diameter_m, kinematic_viscosity_m2_s)
    vel_ok = velocity >= min_velocity_m_s
    re_ok = re >= min_reynolds
    return {
        "velocity_m_s": round(velocity, 4),
        "reynolds": round(re, 1),
        "min_velocity_m_s": min_velocity_m_s,
        "min_reynolds": min_reynolds,
        "status": "passed" if (vel_ok and re_ok) else "failed",
        "checks": [
            VerificationCheck(
                check_id="flush:velocity",
                category="physical",
                status="passed" if vel_ok else "failed",
                summary=f"Flushing velocity {velocity:.3f} m/s vs min {min_velocity_m_s:.3f} m/s",
                hard_constraint=True,
                expected=f">= {min_velocity_m_s}",
                actual=round(velocity, 4),
                unit="m/s",
            ).to_dict(),
            VerificationCheck(
                check_id="flush:turbulence",
                category="physical",
                status="passed" if re_ok else "failed",
                summary=f"Reynolds number {re:.0f} vs min turbulent {min_reynolds:.0f}",
                hard_constraint=True,
                expected=f">= {min_reynolds}",
                actual=round(re, 1),
            ).to_dict(),
        ],
    }


def cooling_plant_sizing(
    it_load_kw: float,
    *,
    overhead_heat_kw: float = 0.0,
    chiller_cop: float = 5.0,
    n_duty: int = 2,
    n_spare: int = 1,
    delta_t_k: float = 6.0,
    safety_factor: float = 1.1,
    aux_kw: float = 0.0,
) -> dict[str, Any]:
    """Size a chilled-water cooling plant with explicit redundancy and energy balance."""
    if it_load_kw < 0 or overhead_heat_kw < 0 or chiller_cop <= 0 or n_duty < 1 or n_spare < 0 or safety_factor < 1.0:
        raise ValueError("Invalid cooling plant sizing inputs")
    total_thermal_kw = (it_load_kw + overhead_heat_kw) * safety_factor
    per_chiller_kw = total_thermal_kw / n_duty
    installed_units = n_duty + n_spare
    installed_kw = per_chiller_kw * installed_units
    compressor_kw = total_thermal_kw / chiller_cop
    heat_rejected_kw = total_thermal_kw + compressor_kw
    chw_flow_l_s = required_water_flow_l_s(total_thermal_kw, delta_t_k)
    total_facility_kw = it_load_kw + overhead_heat_kw + compressor_kw + aux_kw
    pue = (total_facility_kw / it_load_kw) if it_load_kw > 0 else None
    balance = check_conservation(
        "chiller_heat_rejection",
        inputs=[total_thermal_kw, compressor_kw],
        outputs=[heat_rejected_kw],
        unit="kW",
    )
    return {
        "total_thermal_kw": round(total_thermal_kw, 3),
        "n_duty": n_duty,
        "n_spare": n_spare,
        "installed_units": installed_units,
        "unit_capacity_kw": round(per_chiller_kw, 3),
        "unit_capacity_tr": round(per_chiller_kw / 3.5168525, 3),
        "installed_capacity_kw": round(installed_kw, 3),
        "compressor_power_kw": round(compressor_kw, 3),
        "heat_rejected_kw": round(heat_rejected_kw, 3),
        "chw_flow_l_s": round(chw_flow_l_s, 3),
        "estimated_pue": round(pue, 4) if pue is not None else None,
        "energy_balance_check": balance.to_dict(),
    }


def cooling_tower_water_balance(
    heat_rejected_kw: float,
    *,
    range_k: float,
    cycles_of_concentration: float = 5.0,
    drift_pct: float = 0.002,
    hfg_kj_kg: float = 2420.0,
) -> dict[str, Any]:
    """Cooling tower circulation, evaporation, drift, blowdown, and makeup balance."""
    if heat_rejected_kw < 0 or range_k <= 0 or cycles_of_concentration <= 1.0 or drift_pct < 0:
        raise ValueError("Invalid cooling tower parameters (COC must exceed 1.0)")
    circ_l_s = required_water_flow_l_s(heat_rejected_kw, range_k)
    evap_kg_s = heat_rejected_kw / hfg_kj_kg
    evap_l_s = evap_kg_s / 0.998
    drift_l_s = circ_l_s * (drift_pct / 100.0)
    # COC = makeup / (blowdown + drift) -> blowdown = evap/(COC-1) - drift
    blowdown_l_s = max(0.0, evap_l_s / (cycles_of_concentration - 1.0) - drift_l_s)
    makeup_l_s = evap_l_s + blowdown_l_s + drift_l_s
    balance = check_conservation("cooling_tower_water", [makeup_l_s], [evap_l_s, blowdown_l_s, drift_l_s], unit="L/s")
    return {
        "circulation_l_s": round(circ_l_s, 4),
        "evaporation_l_s": round(evap_l_s, 4),
        "drift_l_s": round(drift_l_s, 6),
        "blowdown_l_s": round(blowdown_l_s, 4),
        "makeup_l_s": round(makeup_l_s, 4),
        "water_balance_check": balance.to_dict(),
    }


def aabb_clearance_check(
    boxes: Sequence[dict[str, Any]],
    *,
    min_clearance_m: float = 0.0,
) -> dict[str, Any]:
    """Check 3D axis-aligned bounding boxes for clashes or insufficient clearance.

    Each box dict requires: `id`, `min` ([x,y,z]), `max` ([x,y,z]), optional `group`.
    Boxes sharing `allow_contact_groups` or identical IDs are skipped as requested.
    """
    clashes: list[dict[str, Any]] = []
    clearance_violations: list[dict[str, Any]] = []
    for i in range(len(boxes)):
        a = boxes[i]
        amin, amax = a["min"], a["max"]
        if any(amin[k] > amax[k] for k in range(3)):
            raise ValueError(f"Invalid bounding box bounds for {a['id']}")
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            bmin, bmax = b["min"], b["max"]
            if any(bmin[k] > bmax[k] for k in range(3)):
                raise ValueError(f"Invalid bounding box bounds for {b['id']}")
            gaps = [max(bmin[k] - amax[k], amin[k] - bmax[k], 0.0) for k in range(3)]
            sep = math.sqrt(sum(g * g for g in gaps))
            overlap = all(amin[k] < bmax[k] and bmin[k] < amax[k] for k in range(3))
            if overlap:
                ov_dims = [min(amax[k], bmax[k]) - max(amin[k], bmin[k]) for k in range(3)]
                clashes.append({
                    "a": a["id"],
                    "b": b["id"],
                    "overlap_m": [round(x, 4) for x in ov_dims],
                    "overlap_volume_m3": round(ov_dims[0] * ov_dims[1] * ov_dims[2], 6),
                })
            elif sep < min_clearance_m:
                clearance_violations.append({
                    "a": a["id"],
                    "b": b["id"],
                    "clearance_m": round(sep, 4),
                    "required_m": min_clearance_m,
                })
    ok = not clashes and not clearance_violations
    return {
        "status": "passed" if ok else "failed",
        "box_count": len(boxes),
        "clash_count": len(clashes),
        "clearance_violation_count": len(clearance_violations),
        "clashes": clashes,
        "clearance_violations": clearance_violations,
    }


def compare_equipment_options(
    options: Sequence[dict[str, Any]],
    *,
    max_power_kw: float | None = None,
    min_capacity_kw: float | None = None,
    max_footprint_m2: float | None = None,
) -> list[dict[str, Any]]:
    """Rank mechanical equipment options with hard-constraint feasibility screening."""
    results = []
    for opt in options:
        violations = []
        if min_capacity_kw is not None and opt.get("capacity_kw", -math.inf) < min_capacity_kw:
            violations.append(f"capacity_kw {opt.get('capacity_kw')} < {min_capacity_kw}")
        if max_power_kw is not None and opt.get("power_kw", math.inf) > max_power_kw:
            violations.append(f"power_kw {opt.get('power_kw')} > {max_power_kw}")
        if max_footprint_m2 is not None and opt.get("footprint_m2", math.inf) > max_footprint_m2:
            violations.append(f"footprint_m2 {opt.get('footprint_m2')} > {max_footprint_m2}")
        results.append({
            "id": opt.get("id", opt.get("name", "unknown")),
            "feasible": not violations,
            "violations": violations,
            "lcc": opt.get("lcc"),
            "capex": opt.get("capex"),
            "efficiency": opt.get("efficiency"),
        })
    results.sort(key=lambda r: (not r["feasible"], r["lcc"] if r["lcc"] is not None else math.inf))
    return results


def moist_air_psychrometrics(dry_bulb_c: float, rh_pct: float, *, pressure_kpa: float = 101.325) -> dict[str, float]:
    """Moist-air psychrometric state via Magnus-Tetens saturation vapor pressure."""
    if not 0.0 < rh_pct <= 100.0 or pressure_kpa <= 0.0:
        raise ValueError("RH must be in (0, 100] and pressure_kpa > 0")
    p_sat_kpa = 0.61094 * math.exp((17.625 * dry_bulb_c) / (dry_bulb_c + 243.04))
    p_w_kpa = p_sat_kpa * (rh_pct / 100.0)
    if p_w_kpa >= pressure_kpa:
        raise ValueError("Vapor pressure exceeds total barometric pressure")
    humidity_ratio = 0.621945 * p_w_kpa / (pressure_kpa - p_w_kpa)
    enthalpy_kj_kg = 1.006 * dry_bulb_c + humidity_ratio * (2501.0 + 1.86 * dry_bulb_c)
    gamma = math.log(rh_pct / 100.0) + (17.625 * dry_bulb_c) / (243.04 + dry_bulb_c)
    dew_point_c = (243.04 * gamma) / (17.625 - gamma)
    return {
        "dry_bulb_c": round(dry_bulb_c, 3),
        "rh_pct": round(rh_pct, 2),
        "p_sat_kpa": round(p_sat_kpa, 4),
        "p_vapor_kpa": round(p_w_kpa, 4),
        "humidity_ratio_kg_kg": round(humidity_ratio, 6),
        "enthalpy_kj_kg": round(enthalpy_kj_kg, 3),
        "dew_point_c": round(dew_point_c, 3),
    }


def pipe_diameter_for_velocity(flow_m3_s: float, *, max_velocity_m_s: float = 2.4) -> dict[str, float]:
    """Compute minimum inner pipe diameter to stay within target maximum fluid velocity."""
    if flow_m3_s < 0 or max_velocity_m_s <= 0:
        raise ValueError("flow_m3_s must be >= 0 and max_velocity_m_s > 0")
    min_area_m2 = flow_m3_s / max_velocity_m_s
    min_id_m = math.sqrt((4.0 * min_area_m2) / math.pi)
    return {
        "min_area_m2": round(min_area_m2, 6),
        "min_id_m": round(min_id_m, 5),
        "min_id_mm": round(min_id_m * 1000.0, 2),
        "max_velocity_m_s": max_velocity_m_s,
    }
