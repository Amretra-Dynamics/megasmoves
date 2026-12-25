# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Engineering evidence provenance, verification status model, conservation, and LCC."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Literal, Sequence

FactStatus = Literal["confirmed", "assumed", "reference", "unknown", "conflicting"]
CheckStatus = Literal["passed", "failed", "uncertain", "not_applicable"]

VALID_FACT_STATUSES = frozenset({"confirmed", "assumed", "reference", "unknown", "conflicting"})
VALID_CHECK_STATUSES = frozenset({"passed", "failed", "uncertain", "not_applicable"})

REVIEW_DISCLAIMER = (
    "Engineering analysis output for evaluation and qualified professional review only. "
    "Does not constitute regulatory certification, professional engineering (PE) approval, "
    "or authorization to energize equipment or operate physical machinery."
)


@dataclass(frozen=True)
class EngineeringFact:
    """A single sourced engineering datum distinguishing confirmed inputs from assumptions."""

    id: str
    name: str
    value: Any
    unit: str = ""
    status: FactStatus = "confirmed"
    source_ref: str = ""
    discipline: str = "common"
    note: str = ""

    def __post_init__(self) -> None:
        if self.status not in VALID_FACT_STATUSES:
            raise ValueError(f"Invalid fact status: {self.status!r}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationCheck:
    """Result of one deterministic or independent verification check.

    Unexecuted checks MUST remain 'uncertain' or 'not_applicable', never 'passed'.
    """

    check_id: str
    category: str
    status: CheckStatus
    summary: str
    hard_constraint: bool = False
    expected: Any = None
    actual: Any = None
    unit: str = ""
    evidence_refs: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.status not in VALID_CHECK_STATUSES:
            raise ValueError(f"Invalid check status: {self.status!r}")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence_refs"] = list(self.evidence_refs)
        return data


def check_conservation(
    name: str,
    inputs: Sequence[float],
    outputs: Sequence[float],
    *,
    storage_delta: float = 0.0,
    unit: str = "",
    rel_tol: float = 1e-3,
    abs_tol: float = 1e-6,
    hard_constraint: bool = True,
) -> VerificationCheck:
    """Verify `sum(inputs) - sum(outputs) == storage_delta` within tolerances."""
    all_vals = list(inputs) + list(outputs) + [storage_delta]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in all_vals):
        return VerificationCheck(
            check_id=f"conservation:{name}",
            category="physical",
            status="failed",
            summary=f"{name}: non-finite value in conservation balance",
            hard_constraint=hard_constraint,
            unit=unit,
        )
    total_in = sum(float(v) for v in inputs)
    total_out = sum(float(v) for v in outputs)
    residual = (total_in - total_out) - float(storage_delta)
    scale = max(abs(total_in), abs(total_out), abs(float(storage_delta)), 1.0)
    tol = max(abs_tol, rel_tol * scale)
    ok = abs(residual) <= tol
    return VerificationCheck(
        check_id=f"conservation:{name}",
        category="physical",
        status="passed" if ok else "failed",
        summary=(
            f"{name}: balance closed (residual={residual:.6g} {unit}, tol={tol:.6g})"
            if ok
            else f"{name}: balance imbalance (in={total_in:.6g}, out={total_out:.6g}, delta={storage_delta:.6g}, residual={residual:.6g} {unit})"
        ),
        hard_constraint=hard_constraint,
        expected=round(total_out + float(storage_delta), 9),
        actual=round(total_in, 9),
        unit=unit,
    )


def ple_score_preview(
    constraints: Sequence[VerificationCheck],
    *,
    objective: float | None = None,
    o_naive: float = 0.0,
) -> dict[str, Any]:
    """Compute PLE's documented constraint-objective score preview `s = 0.4*p + 0.6*G*O'`.

    Hard-constraint failures or unresolved hard constraints set G = 0, capping score at 0.4.
    """
    applicable = [c for c in constraints if c.status != "not_applicable"]
    if not applicable:
        return {"score": None, "p": None, "G": None, "O_prime": None, "note": "No applicable checks"}
    passed = sum(1 for c in applicable if c.status == "passed")
    p = passed / len(applicable)
    hard = [c for c in applicable if c.hard_constraint]
    g = 1.0 if all(c.status == "passed" for c in hard) else 0.0
    if objective is None:
        o_prime = 0.0
        score = 0.4 * p if g == 0.0 else 0.4 * p + 0.6 * 0.0
    else:
        denom = 1.0 - o_naive
        raw = 0.0 if denom <= 0 else (objective - o_naive) / denom
        o_prime = max(0.0, min(1.0, raw))
        score = 0.4 * p + 0.6 * g * o_prime
    return {
        "score": round(score, 6),
        "p": round(p, 6),
        "G": int(g),
        "O_prime": round(o_prime, 6),
        "hard_failures": [c.check_id for c in hard if c.status != "passed"],
    }


def life_cycle_cost(
    capex: float,
    annual_om: float,
    annual_energy: float,
    *,
    discount_rate: float,
    years: int,
    energy_escalation_rate: float = 0.0,
    salvage_value: float = 0.0,
    major_replacements: Sequence[tuple[int, float]] = (),
) -> dict[str, Any]:
    """Deterministic NPV life-cycle cost analysis (NIST/FEMP discounting convention)."""
    if years <= 0:
        raise ValueError("Analysis period years must be positive")
    if discount_rate < -0.99:
        raise ValueError("Discount rate out of bounds")
    pv_om = 0.0
    pv_energy = 0.0
    for yr in range(1, years + 1):
        df = (1.0 + discount_rate) ** yr
        pv_om += annual_om / df
        pv_energy += (annual_energy * ((1.0 + energy_escalation_rate) ** (yr - 1))) / df
    pv_repl = 0.0
    for yr, cost in major_replacements:
        if 1 <= yr <= years:
            pv_repl += cost / ((1.0 + discount_rate) ** yr)
    pv_salvage = salvage_value / ((1.0 + discount_rate) ** years)
    total_lcc = capex + pv_om + pv_energy + pv_repl - pv_salvage
    if abs(discount_rate) < 1e-12:
        crf = 1.0 / years
    else:
        crf = discount_rate * ((1.0 + discount_rate) ** years) / (((1.0 + discount_rate) ** years) - 1.0)
    return {
        "capex": round(capex, 2),
        "pv_om": round(pv_om, 2),
        "pv_energy": round(pv_energy, 2),
        "pv_replacements": round(pv_repl, 2),
        "pv_salvage": round(pv_salvage, 2),
        "total_lcc": round(total_lcc, 2),
        "annualized_cost": round(total_lcc * crf, 2),
        "years": years,
        "discount_rate": discount_rate,
        "energy_escalation_rate": energy_escalation_rate,
    }


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
