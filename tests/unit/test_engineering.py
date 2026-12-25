from __future__ import annotations

import math
import pytest

from engineering.civil import calculations as civil
from engineering.common.evidence import VerificationCheck, check_conservation, life_cycle_cost, ple_score_preview
from engineering.common.units import DimensionalError, Quantity, c_to_f, c_to_k, check_dimensional_match, convert, f_to_c, parse_quantity
from engineering.electrical import calculations as elec
from engineering.mechanical import calculations as mech
from engineering.structural import calculations as struct


def test_units_and_dimensional_analysis() -> None:
    assert math.isclose(convert(10.0, "ft", "m"), 3.048, rel_tol=1e-9)
    assert math.isclose(convert(1.0, "TR", "kW"), 3.5168525, rel_tol=1e-5)
    assert math.isclose(convert(1000.0, "psf", "ksf"), 1.0, rel_tol=1e-9)
    assert math.isclose(convert(60.0, "gpm", "L/s"), 3.785411784, rel_tol=1e-6)
    assert math.isclose(f_to_c(c_to_f(22.5)), 22.5, abs_tol=1e-9)
    assert math.isclose(c_to_k(20.0), 293.15, abs_tol=1e-9)
    q = parse_quantity("12.5 kW")
    assert math.isclose(q.to("W"), 12500.0)
    assert check_dimensional_match("MPa", "ksi")["compatible"] is True
    assert check_dimensional_match("kW", "kWh")["compatible"] is False
    with pytest.raises(DimensionalError):
        _ = Quantity.from_unit(5.0, "m") + Quantity.from_unit(2.0, "s")


def test_ple_score_preview_hard_constraint_cap() -> None:
    checks = [
        VerificationCheck("c1", "physical", "passed", "ok", hard_constraint=True),
        VerificationCheck("c2", "physical", "failed", "broken", hard_constraint=True),
        VerificationCheck("c3", "requirements", "passed", "ok", hard_constraint=False),
    ]
    res = ple_score_preview(checks, objective=1.0, o_naive=0.0)
    assert res["G"] == 0
    assert res["score"] <= 0.4
    checks[1] = VerificationCheck("c2", "physical", "passed", "fixed", hard_constraint=True)
    res2 = ple_score_preview(checks, objective=0.75, o_naive=0.5)
    assert res2["G"] == 1
    assert math.isclose(res2["score"], 0.4 * 1.0 + 0.6 * 0.5, abs_tol=1e-6)


def test_mechanical_calculations_and_conservation() -> None:
    assert math.isclose(mech.lmtd(20.0, 20.0), 20.0, abs_tol=1e-9)
    assert mech.water_heat_transfer_kw(10.0, 6.0) > 200.0
    re_turb = mech.reynolds_number(2.0, 0.1, 1.004e-6)
    f = mech.haaland_friction_factor(re_turb, 4.5e-5, 0.1)
    assert 0.01 < f < 0.04
    assert math.isclose(mech.haaland_friction_factor(1000.0, 0.0, 0.1), 0.064, abs_tol=1e-9)
    hl = mech.darcy_weisbach_head_loss_m(f, 50.0, 0.1, 2.0, k_minor=2.5)
    assert hl > 0
    p = mech.pump_power_kw(0.05, 25.0)
    assert p["electric_kw"] > p["shaft_kw"] > p["hydraulic_kw"]
    plant = mech.cooling_plant_sizing(5000.0, overhead_heat_kw=400.0, chiller_cop=5.0, n_duty=2, n_spare=1)
    assert plant["energy_balance_check"]["status"] == "passed"
    assert plant["estimated_pue"] > 1.0
    tower = mech.cooling_tower_water_balance(plant["heat_rejected_kw"], range_k=5.0, cycles_of_concentration=5.0)
    assert tower["water_balance_check"]["status"] == "passed"
    clash = mech.aabb_clearance_check([
        {"id": "a", "min": [0, 0, 0], "max": [2, 2, 2]},
        {"id": "b", "min": [1, 1, 1], "max": [3, 3, 3]},
    ])
    assert clash["status"] == "failed" and clash["clash_count"] == 1
    assert mech.pipe_flushing_velocity_check(0.02, 0.1)["status"] == "passed"
    lcc = life_cycle_cost(100_000, 5_000, 20_000, discount_rate=0.05, years=10)
    assert lcc["total_lcc"] > 100_000


def test_electrical_calculations_and_missing_fault_safety() -> None:
    tri = elec.power_triangle(kw=800.0, pf=0.8)
    assert math.isclose(tri["kva"], 1000.0, abs_tol=1e-3)
    assert math.isclose(tri["kvar"], 600.0, abs_tol=1e-3)
    i3 = elec.three_phase_current_a(1000.0, 480.0, pf=0.9)
    assert 1300 < i3 < 1350
    vd = elec.voltage_drop_check(100.0, 100.0, 480.0, 0.3, 0.15, phase=3, pf=0.9, max_vdrop_pct=3.0)
    assert vd["status"] == "passed"
    # Missing fault current must remain uncertain, never passed!
    brk = elec.breaker_rating_check(100.0, 150.0, aic_ka=None, available_fault_ka=None)
    assert brk["status"] == "uncertain"
    der = elec.feeder_hosting_check(der_kw=500, existing_peak_kw=None, existing_min_kw=200, feeder_thermal_limit_kw=1000)
    assert der["status"] == "uncertain"
    bom = elec.reconcile_bom([{"id": "panel", "qty": 2, "unit_cost": 5000, "extended_cost": 10500}])
    assert bom["status"] == "failed" and bom["mismatch_count"] == 1
    assert elec.redundancy_availability(2, 1, 10000, 4)["system_availability"] > 0.99999


def test_civil_calculations_and_missing_geotech() -> None:
    assert civil.earthworks_average_end_area([(0, 10), (20, 20), (40, 10)]) == 600.0
    assert math.isclose(civil.earthworks_prismoidal(10, 15, 20, 30), 450.0, abs_tol=1e-6)
    ew = civil.earthworks_grid_cut_fill([102, 101], [100, 102], 100.0, swell_factor=1.2, shrinkage_factor=0.9)
    assert ew["cut_bank_m3"] == 200.0 and ew["fill_compacted_m3"] == 100.0
    sp = civil.emergency_spillway_check(15.0, 12.0, 100.0, 101.5, required_freeboard_m=0.3)
    assert sp["status"] == "passed"
    # Missing geotech MUST return uncertain
    bc = civil.terzaghi_bearing_capacity(cohesion_kpa=None, phi_deg=30, unit_weight_kn_m3=18, depth_m=1.5, width_m=2.0)
    assert bc["status"] == "uncertain"
    sc = civil.consolidation_settlement_clay([{"thickness_m": 4.0, "e0": 0.9, "sigma0_eff_kpa": 80.0, "delta_sigma_kpa": 40.0, "Cc": None}])
    assert sc["status"] == "uncertain"
    sc_ok = civil.consolidation_settlement_clay([{"thickness_m": 3.0, "e0": 0.9, "sigma0_eff_kpa": 100.0, "delta_sigma_kpa": 50.0, "Cc": 0.25, "sigma_p_kpa": 120.0, "Cr": 0.05}], allowable_settlement_mm=100.0)
    assert sc_ok["status"] == "passed" and sc_ok["total_settlement_mm"] > 0
    assert civil.proctor_compaction_acceptance([{"id": "T1", "compaction_pct": 92.0, "moisture_pct": 12.0, "optimum_moisture_pct": 12.0}])["status"] == "failed"
    assert civil.audit_cost_estimate([{"id": "a", "qty": 10, "unit_cost": 50, "extended_cost": 500}], stated_subtotal=500, contingency_pct=10, stated_total=550)["status"] == "passed"
    assert check_conservation("flow", [10, 5], [14.999], rel_tol=1e-3).status == "passed"


def test_structural_calculations() -> None:
    lrfd = struct.lrfd_combinations(dead=20, live=50, roof_live=12, wind=20)
    assert lrfd["governing_max"]["name"] == "1.2D+1.6L+0.5(Lr/S/R)"
    asd = struct.asd_combinations(dead=20, live=50, wind=20)
    assert asd["governing_max"]["value"] == 70.0
    diaph = struct.diaphragm_shear_analysis(300.0, 200.0, 100.0)
    assert diaph["unit_shear_plf"] == 300.0 and diaph["chord_force_lb"] == 15000.0
    assert struct.wind_diaphragm_line_load_plf(25.0, 20.0, parapet_height_ft=4.0) == 350.0
    seis = struct.seismic_base_shear(1.0, 1000.0, r_factor=6.0)
    assert seis["base_shear"] > 100.0
    deck = struct.check_roof_deck_option(
        {"id": "d1", "gravity_cap_psf": 60, "diaphragm_shear_cap_plf": 400, "max_span_ft": 8},
        gravity_demand_psf=45, diaphragm_shear_demand_plf=300, span_ft=6,
    )
    assert deck["feasible"] is True
    assert struct.bolt_connection_check(100, 4, 50, 80)["status"] == "passed"
