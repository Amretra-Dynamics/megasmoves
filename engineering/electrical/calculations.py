# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""General-purpose electrical engineering calculations and compliance checks.

SAFETY NOTE: Real-world electrical energization, switching, and equipment
operation are strictly outside autonomous execution scope. All outputs require
qualified engineering review prior to physical implementation.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from engineering.common.evidence import REVIEW_DISCLAIMER, VerificationCheck

ELECTRICAL_SAFETY_NOTE = (
    "Physical energization, backfeed authorization, and switching operations are outside "
    "autonomous scope. " + REVIEW_DISCLAIMER
)


def power_triangle(
    *,
    kw: float | None = None,
    kva: float | None = None,
    kvar: float | None = None,
    pf: float | None = None,
) -> dict[str, float]:
    """Solve AC power triangle from any two consistent parameters."""
    if pf is not None and not 0.0 < pf <= 1.0:
        raise ValueError("Power factor must be in (0, 1]")
    if kw is not None and pf is not None:
        s = kw / pf
        q = math.sqrt(max(0.0, s * s - kw * kw))
    elif kva is not None and pf is not None:
        s = kva
        kw = s * pf
        q = math.sqrt(max(0.0, s * s - kw * kw))
    elif kw is not None and kva is not None:
        if kva < abs(kw):
            raise ValueError("Apparent power kVA cannot be less than real power kW")
        s = kva
        q = math.sqrt(max(0.0, s * s - kw * kw))
        pf = abs(kw) / s if s > 0 else 1.0
    elif kw is not None and kvar is not None:
        q = kvar
        s = math.sqrt(kw * kw + q * q)
        pf = abs(kw) / s if s > 0 else 1.0
    else:
        raise ValueError("Provide (kw, pf), (kva, pf), (kw, kva), or (kw, kvar)")
    return {"kw": round(kw, 4), "kva": round(s, 4), "kvar": round(q, 4), "pf": round(pf, 6)}


def three_phase_current_a(power_kw: float, voltage_ll_v: float, *, pf: float = 0.9, efficiency: float = 1.0) -> float:
    if voltage_ll_v <= 0 or not 0 < pf <= 1.0 or not 0 < efficiency <= 1.0 or power_kw < 0:
        raise ValueError("Invalid 3-phase current parameters")
    return (power_kw * 1000.0) / (math.sqrt(3.0) * voltage_ll_v * pf * efficiency)


def single_phase_current_a(power_kw: float, voltage_v: float, *, pf: float = 0.9, efficiency: float = 1.0) -> float:
    if voltage_v <= 0 or not 0 < pf <= 1.0 or not 0 < efficiency <= 1.0 or power_kw < 0:
        raise ValueError("Invalid 1-phase current parameters")
    return (power_kw * 1000.0) / (voltage_v * pf * efficiency)


def electrical_load_summary(
    loads: Sequence[dict[str, Any]],
    *,
    diversity_factor: float = 1.0,
    growth_margin_pct: float = 0.0,
) -> dict[str, Any]:
    """Aggregate connected/demand loads into kW, kVAR, kVA, and effective PF.

    Each load dict: `id`, `kw`, optional `qty` (1), `demand_factor` (1.0), `pf` (0.9), `continuous` (True).
    """
    if diversity_factor < 1.0 or growth_margin_pct < 0.0:
        raise ValueError("diversity_factor must be >= 1.0 and growth_margin_pct >= 0.0")
    connected_kw = 0.0
    demand_kw_sum = 0.0
    demand_kvar_sum = 0.0
    continuous_kw = 0.0
    for item in loads:
        qty = float(item.get("qty", 1))
        kw = float(item["kw"]) * qty
        df = float(item.get("demand_factor", 1.0))
        pf = float(item.get("pf", 0.9))
        if kw < 0 or not 0.0 <= df <= 1.5 or not 0.0 < pf <= 1.0:
            raise ValueError(f"Invalid load entry: {item!r}")
        d_kw = kw * df
        d_kvar = d_kw * math.tan(math.acos(pf))
        connected_kw += kw
        demand_kw_sum += d_kw
        demand_kvar_sum += d_kvar
        if item.get("continuous", True):
            continuous_kw += d_kw
    diversified_kw = demand_kw_sum / diversity_factor
    diversified_kvar = demand_kvar_sum / diversity_factor
    design_kw = diversified_kw * (1.0 + growth_margin_pct / 100.0)
    design_kvar = diversified_kvar * (1.0 + growth_margin_pct / 100.0)
    design_kva = math.sqrt(design_kw**2 + design_kvar**2)
    eff_pf = design_kw / design_kva if design_kva > 0 else 1.0
    return {
        "connected_kw": round(connected_kw, 3),
        "demand_kw_before_diversity": round(demand_kw_sum, 3),
        "diversified_kw": round(diversified_kw, 3),
        "continuous_kw": round(continuous_kw / diversity_factor, 3),
        "design_kw": round(design_kw, 3),
        "design_kvar": round(design_kvar, 3),
        "design_kva": round(design_kva, 3),
        "effective_pf": round(eff_pf, 4),
        "safety_note": ELECTRICAL_SAFETY_NOTE,
    }


def voltage_drop_check(
    current_a: float,
    one_way_length_m: float,
    voltage_v: float,
    r_ohm_per_km: float,
    x_ohm_per_km: float,
    *,
    phase: int = 3,
    pf: float = 0.9,
    max_vdrop_pct: float = 3.0,
    parallel_sets: int = 1,
) -> dict[str, Any]:
    """AC impedance voltage-drop calculation (`k * I * L * (R*cos + X*sin)`)."""
    if phase not in (1, 3) or parallel_sets < 1 or voltage_v <= 0 or one_way_length_m < 0 or current_a < 0:
        raise ValueError("Invalid voltage drop inputs")
    if not 0.0 < pf <= 1.0:
        raise ValueError("Power factor must be in (0, 1]")
    k = math.sqrt(3.0) if phase == 3 else 2.0
    sin_phi = math.sqrt(max(0.0, 1.0 - pf * pf))
    length_km = one_way_length_m / 1000.0
    i_per_set = current_a / parallel_sets
    v_drop = k * i_per_set * length_km * (r_ohm_per_km * pf + x_ohm_per_km * sin_phi)
    v_drop_pct = (v_drop / voltage_v) * 100.0
    ok = v_drop_pct <= max_vdrop_pct
    return {
        "voltage_drop_v": round(v_drop, 4),
        "voltage_drop_pct": round(v_drop_pct, 4),
        "max_vdrop_pct": max_vdrop_pct,
        "status": "passed" if ok else "failed",
        "check": VerificationCheck(
            check_id="electrical:voltage_drop",
            category="physical",
            status="passed" if ok else "failed",
            summary=f"Voltage drop {v_drop_pct:.3f}% vs max {max_vdrop_pct:.3f}%",
            hard_constraint=True,
            expected=f"<= {max_vdrop_pct}%",
            actual=round(v_drop_pct, 4),
            unit="%",
        ).to_dict(),
    }


def derated_ampacity(
    base_ampacity_a: float,
    *,
    parallel_sets: int = 1,
    ambient_factor: float = 1.0,
    grouping_factor: float = 1.0,
    soil_rho_factor: float = 1.0,
    duct_bank_factor: float = 1.0,
) -> float:
    if base_ampacity_a < 0 or parallel_sets < 1:
        raise ValueError("Invalid ampacity inputs")
    for f in (ambient_factor, grouping_factor, soil_rho_factor, duct_bank_factor):
        if not 0.0 < f <= 2.0:
            raise ValueError(f"Derating factor out of bounds: {f}")
    return base_ampacity_a * parallel_sets * ambient_factor * grouping_factor * soil_rho_factor * duct_bank_factor


def cable_sizing_check(
    load_a: float,
    one_way_length_m: float,
    voltage_v: float,
    catalog: Sequence[dict[str, Any]],
    *,
    phase: int = 3,
    pf: float = 0.9,
    continuous: bool = True,
    max_vdrop_pct: float = 3.0,
    ambient_factor: float = 1.0,
    grouping_factor: float = 1.0,
    duct_bank_factor: float = 1.0,
    max_parallel_sets: int = 4,
) -> dict[str, Any]:
    """Select the lowest-cost compliant cable option (continuous 125% rule + ampacity + Vdrop)."""
    design_a = load_a * (1.25 if continuous else 1.0)
    feasible: list[dict[str, Any]] = []
    for cable in catalog:
        for n_sets in range(1, max_parallel_sets + 1):
            amp = derated_ampacity(
                float(cable["ampacity_a"]),
                parallel_sets=n_sets,
                ambient_factor=ambient_factor,
                grouping_factor=grouping_factor,
                duct_bank_factor=duct_bank_factor,
            )
            vd = voltage_drop_check(
                load_a,
                one_way_length_m,
                voltage_v,
                float(cable["r_ohm_per_km"]),
                float(cable["x_ohm_per_km"]),
                phase=phase,
                pf=pf,
                max_vdrop_pct=max_vdrop_pct,
                parallel_sets=n_sets,
            )
            if amp >= design_a and vd["status"] == "passed":
                cost = float(cable.get("cost_per_m", 0.0)) * n_sets * one_way_length_m
                feasible.append({
                    "size": cable["size"],
                    "parallel_sets": n_sets,
                    "derated_ampacity_a": round(amp, 2),
                    "design_current_a": round(design_a, 2),
                    "voltage_drop_pct": vd["voltage_drop_pct"],
                    "total_cost": round(cost, 2),
                })
                break  # fewest parallel sets for this cable size
    feasible.sort(key=lambda c: (c["total_cost"], c["parallel_sets"], c["derated_ampacity_a"]))
    return {
        "status": "passed" if feasible else "failed",
        "selected": feasible[0] if feasible else None,
        "feasible_count": len(feasible),
        "alternatives": feasible[:5],
        "safety_note": ELECTRICAL_SAFETY_NOTE,
    }


def transformer_loading_check(load_kva: float, rated_kva: float, *, max_loading_pct: float = 100.0) -> dict[str, Any]:
    if rated_kva <= 0 or load_kva < 0:
        raise ValueError("Invalid transformer rating inputs")
    loading_pct = (load_kva / rated_kva) * 100.0
    ok = loading_pct <= max_loading_pct
    return {
        "loading_pct": round(loading_pct, 2),
        "headroom_kva": round(rated_kva * (max_loading_pct / 100.0) - load_kva, 2),
        "status": "passed" if ok else "failed",
    }


def breaker_rating_check(
    load_a: float,
    breaker_rating_a: float,
    *,
    aic_ka: float | None = None,
    available_fault_ka: float | None = None,
    continuous: bool = True,
) -> dict[str, Any]:
    required_a = load_a * (1.25 if continuous else 1.0)
    amp_ok = breaker_rating_a >= required_a
    checks = [
        VerificationCheck(
            check_id="breaker:ampacity",
            category="physical",
            status="passed" if amp_ok else "failed",
            summary=f"Breaker {breaker_rating_a} A vs required {required_a:.1f} A",
            hard_constraint=True,
            expected=f">= {round(required_a, 2)}",
            actual=breaker_rating_a,
            unit="A",
        )
    ]
    if aic_ka is not None and available_fault_ka is not None:
        sc_ok = aic_ka >= available_fault_ka
        checks.append(
            VerificationCheck(
                check_id="breaker:short_circuit",
                category="physical",
                status="passed" if sc_ok else "failed",
                summary=f"AIC {aic_ka} kA vs available fault {available_fault_ka} kA",
                hard_constraint=True,
                expected=f">= {available_fault_ka}",
                actual=aic_ka,
                unit="kA",
            )
        )
    else:
        checks.append(
            VerificationCheck(
                check_id="breaker:short_circuit",
                category="physical",
                status="uncertain",
                summary="Short-circuit AIC or available fault current missing; cannot verify interrupting rating",
                hard_constraint=True,
            )
        )
    overall = "passed" if all(c.status == "passed" for c in checks) else ("failed" if any(c.status == "failed" for c in checks) else "uncertain")
    return {"status": overall, "checks": [c.to_dict() for c in checks], "safety_note": ELECTRICAL_SAFETY_NOTE}


def redundancy_availability(n_duty: int, n_spare: int, mtbf_hr: float, mttr_hr: float) -> dict[str, Any]:
    """Steady-state k-out-of-n parallel component availability (independent identical units)."""
    if n_duty < 1 or n_spare < 0 or mtbf_hr <= 0 or mttr_hr < 0:
        raise ValueError("Invalid redundancy inputs")
    n_total = n_duty + n_spare
    a_unit = mtbf_hr / (mtbf_hr + mttr_hr)
    sys_avail = sum(
        math.comb(n_total, k) * (a_unit**k) * ((1.0 - a_unit) ** (n_total - k))
        for k in range(n_duty, n_total + 1)
    )
    return {
        "configuration": f"{n_duty}+{n_spare}",
        "unit_availability": round(a_unit, 8),
        "system_availability": round(sys_avail, 10),
        "expected_downtime_min_per_year": round((1.0 - sys_avail) * 525960.0, 4),
    }


def feeder_hosting_check(
    *,
    der_kw: float,
    existing_peak_kw: float | None,
    existing_min_kw: float | None,
    feeder_thermal_limit_kw: float | None,
    voltage_rise_pct: float | None = None,
    max_voltage_rise_pct: float = 3.0,
) -> dict[str, Any]:
    """Screen DER/PV interconnection request without inventing missing feeder ratings."""
    checks: list[VerificationCheck] = []
    if feeder_thermal_limit_kw is None or existing_peak_kw is None:
        checks.append(VerificationCheck("feeder:thermal", "physical", "uncertain", "Feeder thermal limit or load missing", True))
    else:
        ok = der_kw <= feeder_thermal_limit_kw
        checks.append(
            VerificationCheck(
                "feeder:thermal",
                "physical",
                "passed" if ok else "failed",
                f"DER {der_kw} kW vs thermal limit {feeder_thermal_limit_kw} kW",
                True,
                f"<= {feeder_thermal_limit_kw}",
                der_kw,
                "kW",
            )
        )
    if existing_min_kw is None:
        checks.append(VerificationCheck("feeder:backfeed_15pct", "physical", "uncertain", "Minimum daytime load missing", True))
    else:
        reverse_kw = der_kw - existing_min_kw
        checks.append(
            VerificationCheck(
                "feeder:reverse_power",
                "physical",
                "passed" if reverse_kw <= 0 else "uncertain",
                f"Net reverse flow at min load: {reverse_kw:.1f} kW (positive requires protection/voltage review)",
                False,
                "<= 0",
                round(reverse_kw, 2),
                "kW",
            )
        )
    if voltage_rise_pct is None:
        checks.append(VerificationCheck("feeder:voltage_rise", "physical", "uncertain", "Voltage rise calculation missing", True))
    else:
        ok = voltage_rise_pct <= max_voltage_rise_pct
        checks.append(
            VerificationCheck(
                "feeder:voltage_rise",
                "physical",
                "passed" if ok else "failed",
                f"Voltage rise {voltage_rise_pct:.2f}% vs max {max_voltage_rise_pct:.2f}%",
                True,
                f"<= {max_voltage_rise_pct}%",
                round(voltage_rise_pct, 3),
                "%",
            )
        )
    status = "failed" if any(c.status == "failed" for c in checks) else ("uncertain" if any(c.status == "uncertain" for c in checks) else "passed")
    return {"status": status, "checks": [c.to_dict() for c in checks], "safety_note": ELECTRICAL_SAFETY_NOTE}


def reconcile_bom(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Reconcile electrical/material BOM quantities, unit prices, and line extensions."""
    total = 0.0
    mismatches = []
    for item in items:
        qty = float(item["qty"])
        rate = float(item["unit_cost"])
        expected_ext = round(qty * rate, 2)
        stated_ext = item.get("extended_cost")
        if stated_ext is not None and not math.isclose(float(stated_ext), expected_ext, abs_tol=0.02):
            mismatches.append({
                "id": item.get("id", item.get("description", "")),
                "stated": stated_ext,
                "computed": expected_ext,
                "diff": round(float(stated_ext) - expected_ext, 2),
            })
        total += expected_ext
    return {
        "line_count": len(items),
        "computed_total": round(total, 2),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "status": "passed" if not mismatches else "failed",
    }


def dc_voltage_drop_check(
    current_a: float,
    one_way_length_m: float,
    voltage_v: float,
    r_ohm_per_km: float,
    *,
    max_vdrop_pct: float = 3.0,
    parallel_sets: int = 1,
) -> dict[str, Any]:
    """DC two-wire voltage drop check (`2 * I * L * R / parallel_sets`)."""
    if voltage_v <= 0 or one_way_length_m < 0 or current_a < 0 or parallel_sets < 1 or r_ohm_per_km < 0:
        raise ValueError("Invalid DC voltage drop inputs")
    v_drop = 2.0 * (current_a / parallel_sets) * (one_way_length_m / 1000.0) * r_ohm_per_km
    v_drop_pct = (v_drop / voltage_v) * 100.0
    ok = v_drop_pct <= max_vdrop_pct
    return {
        "voltage_drop_v": round(v_drop, 4),
        "voltage_drop_pct": round(v_drop_pct, 4),
        "max_vdrop_pct": max_vdrop_pct,
        "status": "passed" if ok else "failed",
    }


def transformer_secondary_fault_ka(rated_kva: float, voltage_ll_v: float, impedance_pct: float) -> dict[str, float]:
    """Bolted 3-phase symmetrical fault current at transformer secondary (infinite primary bus)."""
    if rated_kva <= 0 or voltage_ll_v <= 0 or impedance_pct <= 0:
        raise ValueError("Transformer kVA, voltage, and impedance % must be positive")
    fla = (rated_kva * 1000.0) / (math.sqrt(3.0) * voltage_ll_v)
    isc_a = fla / (impedance_pct / 100.0)
    return {"full_load_a": round(fla, 2), "fault_current_ka": round(isc_a / 1000.0, 3), "impedance_pct": impedance_pct}


def der_voltage_rise_pct(p_kw: float, q_kvar: float, r_ohm: float, x_ohm: float, voltage_ll_v: float) -> float:
    """Approximate feeder voltage rise percentage `(P*R + Q*X) / V_LL^2 * 100` (consistent kW/kVAR/V)."""
    if voltage_ll_v <= 0:
        raise ValueError("voltage_ll_v must be positive")
    return round(((p_kw * 1000.0 * r_ohm + q_kvar * 1000.0 * x_ohm) / (voltage_ll_v**2)) * 100.0, 4)
