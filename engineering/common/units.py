# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Unit handling and dimensional analysis with zero external dependencies.

Uses exact SI base dimension exponents `(M, L, T, I, Theta, N, J)`:
  M: mass (kg), L: length (m), T: time (s), I: electric current (A),
  Theta: thermodynamic temperature (K), N: amount (mol), J: luminous intensity (cd).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Tuple

Dims = Tuple[int, int, int, int, int, int, int]

DIM_DIMENSIONLESS: Dims = (0, 0, 0, 0, 0, 0, 0)
DIM_MASS: Dims = (1, 0, 0, 0, 0, 0, 0)
DIM_LENGTH: Dims = (0, 1, 0, 0, 0, 0, 0)
DIM_TIME: Dims = (0, 0, 1, 0, 0, 0, 0)
DIM_CURRENT: Dims = (0, 0, 0, 1, 0, 0, 0)
DIM_TEMP: Dims = (0, 0, 0, 0, 1, 0, 0)
DIM_AMOUNT: Dims = (0, 0, 0, 0, 0, 1, 0)
DIM_LUMINOUS: Dims = (0, 0, 0, 0, 0, 0, 1)

DIM_AREA: Dims = (0, 2, 0, 0, 0, 0, 0)
DIM_VOLUME: Dims = (0, 3, 0, 0, 0, 0, 0)
DIM_VELOCITY: Dims = (0, 1, -1, 0, 0, 0, 0)
DIM_ACCEL: Dims = (0, 1, -2, 0, 0, 0, 0)
DIM_FLOW_VOL: Dims = (0, 3, -1, 0, 0, 0, 0)
DIM_DENSITY: Dims = (1, -3, 0, 0, 0, 0, 0)
DIM_FORCE: Dims = (1, 1, -2, 0, 0, 0, 0)
DIM_PRESSURE: Dims = (1, -1, -2, 0, 0, 0, 0)
DIM_ENERGY: Dims = (1, 2, -2, 0, 0, 0, 0)
DIM_POWER: Dims = (1, 2, -3, 0, 0, 0, 0)
DIM_VOLTAGE: Dims = (1, 2, -3, -1, 0, 0, 0)
DIM_RESISTANCE: Dims = (1, 2, -3, -2, 0, 0, 0)
DIM_FREQUENCY: Dims = (0, 0, -1, 0, 0, 0, 0)
DIM_MOMENT: Dims = (1, 2, -2, 0, 0, 0, 0)
DIM_LINE_LOAD: Dims = (1, 0, -2, 0, 0, 0, 0)
DIM_DYNAMIC_VISCOSITY: Dims = (1, -1, -1, 0, 0, 0, 0)
DIM_KINEMATIC_VISCOSITY: Dims = (0, 2, -1, 0, 0, 0, 0)
DIM_SPECIFIC_HEAT: Dims = (0, 2, -2, 0, -1, 0, 0)
DIM_THERMAL_COND: Dims = (1, 1, -3, 0, -1, 0, 0)
DIM_HEAT_TRANSFER_COEFF: Dims = (1, 0, -3, 0, -1, 0, 0)

_G = 9.80665
_FT = 0.3048
_IN = 0.0254
_LB = 0.45359237
_LBF = _LB * _G
_BTU_IT = 1055.05585262
_GAL_US = 0.003785411784


def _mul_dims(a: Dims, b: Dims) -> Dims:
    return tuple(x + y for x, y in zip(a, b))  # type: ignore[return-value]


def _div_dims(a: Dims, b: Dims) -> Dims:
    return tuple(x - y for x, y in zip(a, b))  # type: ignore[return-value]


def _pow_dims(a: Dims, exp: int) -> Dims:
    return tuple(x * exp for x in a)  # type: ignore[return-value]


def format_dims(dims: Dims) -> str:
    symbols = ("kg", "m", "s", "A", "K", "mol", "cd")
    pos = [f"{s}^{e}" if e != 1 else s for s, e in zip(symbols, dims) if e > 0]
    neg = [f"{s}^{-e}" if e != -1 else s for s, e in zip(symbols, dims) if e < 0]
    if not pos and not neg:
        return "dimensionless"
    if not neg:
        return "*".join(pos)
    num = "*".join(pos) if pos else "1"
    return f"{num}/{'*'.join(neg)}"


# (scale_to_SI, dims)
UNIT_TABLE: dict[str, tuple[float, Dims]] = {
    "1": (1.0, DIM_DIMENSIONLESS),
    "": (1.0, DIM_DIMENSIONLESS),
    "%": (0.01, DIM_DIMENSIONLESS),
    "pct": (0.01, DIM_DIMENSIONLESS),
    # Mass
    "kg": (1.0, DIM_MASS),
    "g": (1e-3, DIM_MASS),
    "mg": (1e-6, DIM_MASS),
    "t": (1000.0, DIM_MASS),
    "tonne": (1000.0, DIM_MASS),
    "lb": (_LB, DIM_MASS),
    "lbm": (_LB, DIM_MASS),
    "ton": (2000.0 * _LB, DIM_MASS),
    "short_ton": (2000.0 * _LB, DIM_MASS),
    "long_ton": (2240.0 * _LB, DIM_MASS),
    # Length
    "m": (1.0, DIM_LENGTH),
    "mm": (1e-3, DIM_LENGTH),
    "cm": (1e-2, DIM_LENGTH),
    "km": (1000.0, DIM_LENGTH),
    "in": (_IN, DIM_LENGTH),
    "ft": (_FT, DIM_LENGTH),
    "yd": (3.0 * _FT, DIM_LENGTH),
    "mi": (5280.0 * _FT, DIM_LENGTH),
    # Time
    "s": (1.0, DIM_TIME),
    "sec": (1.0, DIM_TIME),
    "ms": (1e-3, DIM_TIME),
    "min": (60.0, DIM_TIME),
    "h": (3600.0, DIM_TIME),
    "hr": (3600.0, DIM_TIME),
    "day": (86400.0, DIM_TIME),
    "yr": (365.25 * 86400.0, DIM_TIME),
    # Area
    "m2": (1.0, DIM_AREA),
    "m^2": (1.0, DIM_AREA),
    "cm2": (1e-4, DIM_AREA),
    "mm2": (1e-6, DIM_AREA),
    "km2": (1e6, DIM_AREA),
    "ft2": (_FT**2, DIM_AREA),
    "ft^2": (_FT**2, DIM_AREA),
    "sf": (_FT**2, DIM_AREA),
    "in2": (_IN**2, DIM_AREA),
    "in^2": (_IN**2, DIM_AREA),
    "yd2": ((3.0 * _FT) ** 2, DIM_AREA),
    "sy": ((3.0 * _FT) ** 2, DIM_AREA),
    "acre": (43560.0 * _FT**2, DIM_AREA),
    "ha": (1e4, DIM_AREA),
    # Volume
    "m3": (1.0, DIM_VOLUME),
    "m^3": (1.0, DIM_VOLUME),
    "L": (1e-3, DIM_VOLUME),
    "l": (1e-3, DIM_VOLUME),
    "mL": (1e-6, DIM_VOLUME),
    "gal": (_GAL_US, DIM_VOLUME),
    "ft3": (_FT**3, DIM_VOLUME),
    "cf": (_FT**3, DIM_VOLUME),
    "in3": (_IN**3, DIM_VOLUME),
    "yd3": ((3.0 * _FT) ** 3, DIM_VOLUME),
    "cy": ((3.0 * _FT) ** 3, DIM_VOLUME),
    # Velocity
    "m/s": (1.0, DIM_VELOCITY),
    "km/h": (1000.0 / 3600.0, DIM_VELOCITY),
    "ft/s": (_FT, DIM_VELOCITY),
    "fps": (_FT, DIM_VELOCITY),
    "fpm": (_FT / 60.0, DIM_VELOCITY),
    "mph": (5280.0 * _FT / 3600.0, DIM_VELOCITY),
    # Volumetric flow
    "m3/s": (1.0, DIM_FLOW_VOL),
    "m3/h": (1.0 / 3600.0, DIM_FLOW_VOL),
    "L/s": (1e-3, DIM_FLOW_VOL),
    "L/min": (1e-3 / 60.0, DIM_FLOW_VOL),
    "lpm": (1e-3 / 60.0, DIM_FLOW_VOL),
    "gpm": (_GAL_US / 60.0, DIM_FLOW_VOL),
    "cfm": (_FT**3 / 60.0, DIM_FLOW_VOL),
    # Density
    "kg/m3": (1.0, DIM_DENSITY),
    "g/cm3": (1000.0, DIM_DENSITY),
    "lb/ft3": (_LB / _FT**3, DIM_DENSITY),
    "pcf": (_LB / _FT**3, DIM_DENSITY),
    # Force
    "N": (1.0, DIM_FORCE),
    "kN": (1e3, DIM_FORCE),
    "MN": (1e6, DIM_FORCE),
    "lbf": (_LBF, DIM_FORCE),
    "kip": (1000.0 * _LBF, DIM_FORCE),
    "kips": (1000.0 * _LBF, DIM_FORCE),
    # Line load / unit shear
    "N/m": (1.0, DIM_LINE_LOAD),
    "kN/m": (1e3, DIM_LINE_LOAD),
    "plf": (_LBF / _FT, DIM_LINE_LOAD),
    "klf": (1000.0 * _LBF / _FT, DIM_LINE_LOAD),
    "lbf/ft": (_LBF / _FT, DIM_LINE_LOAD),
    "kip/ft": (1000.0 * _LBF / _FT, DIM_LINE_LOAD),
    # Pressure / stress
    "Pa": (1.0, DIM_PRESSURE),
    "kPa": (1e3, DIM_PRESSURE),
    "MPa": (1e6, DIM_PRESSURE),
    "GPa": (1e9, DIM_PRESSURE),
    "bar": (1e5, DIM_PRESSURE),
    "psi": (_LBF / _IN**2, DIM_PRESSURE),
    "ksi": (1000.0 * _LBF / _IN**2, DIM_PRESSURE),
    "psf": (_LBF / _FT**2, DIM_PRESSURE),
    "ksf": (1000.0 * _LBF / _FT**2, DIM_PRESSURE),
    "inwc": (249.08891, DIM_PRESSURE),
    # Energy
    "J": (1.0, DIM_ENERGY),
    "kJ": (1e3, DIM_ENERGY),
    "MJ": (1e6, DIM_ENERGY),
    "GJ": (1e9, DIM_ENERGY),
    "Wh": (3600.0, DIM_ENERGY),
    "kWh": (3.6e6, DIM_ENERGY),
    "MWh": (3.6e9, DIM_ENERGY),
    "Btu": (_BTU_IT, DIM_ENERGY),
    "BTU": (_BTU_IT, DIM_ENERGY),
    "kBtu": (1e3 * _BTU_IT, DIM_ENERGY),
    "MMBtu": (1e6 * _BTU_IT, DIM_ENERGY),
    "ton_h": (12000.0 * _BTU_IT, DIM_ENERGY),
    # Moment
    "N*m": (1.0, DIM_MOMENT),
    "Nm": (1.0, DIM_MOMENT),
    "kN*m": (1e3, DIM_MOMENT),
    "kNm": (1e3, DIM_MOMENT),
    "lbf*ft": (_LBF * _FT, DIM_MOMENT),
    "ft*lbf": (_LBF * _FT, DIM_MOMENT),
    "kip*ft": (1000.0 * _LBF * _FT, DIM_MOMENT),
    "kip*in": (1000.0 * _LBF * _IN, DIM_MOMENT),
    # Power
    "W": (1.0, DIM_POWER),
    "kW": (1e3, DIM_POWER),
    "MW": (1e6, DIM_POWER),
    "GW": (1e9, DIM_POWER),
    "hp": (745.6998715822702, DIM_POWER),
    "Btu/h": (_BTU_IT / 3600.0, DIM_POWER),
    "Btuh": (_BTU_IT / 3600.0, DIM_POWER),
    "kBtuh": (1e3 * _BTU_IT / 3600.0, DIM_POWER),
    "MBH": (1e3 * _BTU_IT / 3600.0, DIM_POWER),
    "MMBtuh": (1e6 * _BTU_IT / 3600.0, DIM_POWER),
    "ton_ref": (12000.0 * _BTU_IT / 3600.0, DIM_POWER),
    "TR": (12000.0 * _BTU_IT / 3600.0, DIM_POWER),
    # Electrical
    "A": (1.0, DIM_CURRENT),
    "mA": (1e-3, DIM_CURRENT),
    "kA": (1e3, DIM_CURRENT),
    "V": (1.0, DIM_VOLTAGE),
    "mV": (1e-3, DIM_VOLTAGE),
    "kV": (1e3, DIM_VOLTAGE),
    "ohm": (1.0, DIM_RESISTANCE),
    "kohm": (1e3, DIM_RESISTANCE),
    "mohm": (1e-3, DIM_RESISTANCE),
    "Hz": (1.0, DIM_FREQUENCY),
    "VA": (1.0, DIM_POWER),
    "kVA": (1e3, DIM_POWER),
    "MVA": (1e6, DIM_POWER),
    "VAR": (1.0, DIM_POWER),
    "kVAR": (1e3, DIM_POWER),
    "MVAR": (1e6, DIM_POWER),
    # Temperature intervals (not affine absolute temperatures!)
    "K": (1.0, DIM_TEMP),
    "degC": (1.0, DIM_TEMP),
    "degF": (5.0 / 9.0, DIM_TEMP),
    "degR": (5.0 / 9.0, DIM_TEMP),
    # Thermal properties
    "J/(kg*K)": (1.0, DIM_SPECIFIC_HEAT),
    "kJ/(kg*K)": (1e3, DIM_SPECIFIC_HEAT),
    "W/(m*K)": (1.0, DIM_THERMAL_COND),
    "W/(m2*K)": (1.0, DIM_HEAT_TRANSFER_COEFF),
}

_UNIT_ALIASES = {
    "sq ft": "ft2",
    "sq_ft": "ft2",
    "cu yd": "yd3",
    "cu_yd": "yd3",
    "tons": "ton",
    "lbs": "lb",
    "hrs": "hr",
    "ohms": "ohm",
    "°C": "degC",
    "°F": "degF",
}


class DimensionalError(ValueError):
    """Raised when units are incompatible or unknown."""


def _lookup_unit(unit: str) -> tuple[float, Dims]:
    clean = unit.strip()
    clean = _UNIT_ALIASES.get(clean, clean)
    if clean in UNIT_TABLE:
        return UNIT_TABLE[clean]
    # Try simple compound `num/den` of known units
    if clean.count("/") == 1 and "(" not in clean and ")" not in clean:
        num, den = clean.split("/", 1)
        if num.strip() in UNIT_TABLE and den.strip() in UNIT_TABLE:
            ns, nd = UNIT_TABLE[num.strip()]
            ds, dd = UNIT_TABLE[den.strip()]
            return (ns / ds, _div_dims(nd, dd))
    raise DimensionalError(f"Unknown unit: {unit!r}")


@dataclass(frozen=True)
class Quantity:
    """Physical quantity stored internally in coherent SI base units."""

    si_value: float
    dims: Dims
    unit: str = ""

    def __post_init__(self) -> None:
        if not math.isfinite(self.si_value):
            raise ValueError(f"Non-finite quantity value: {self.si_value!r}")

    @classmethod
    def from_unit(cls, value: float, unit: str) -> "Quantity":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise TypeError(f"Quantity value must be numeric, got {type(value).__name__}")
        scale, dims = _lookup_unit(unit)
        return cls(si_value=float(value) * scale, dims=dims, unit=unit.strip())

    def to(self, unit: str) -> float:
        scale, dims = _lookup_unit(unit)
        if dims != self.dims:
            raise DimensionalError(
                f"Cannot convert {self.unit or format_dims(self.dims)} "
                f"({format_dims(self.dims)}) to {unit!r} ({format_dims(dims)})"
            )
        return self.si_value / scale

    def _same_dims(self, other: "Quantity", op: str) -> None:
        if self.dims != other.dims:
            raise DimensionalError(
                f"Incompatible dimensions for {op}: "
                f"{format_dims(self.dims)} vs {format_dims(other.dims)}"
            )

    def __add__(self, other: "Quantity") -> "Quantity":
        if not isinstance(other, Quantity):
            return NotImplemented
        self._same_dims(other, "+")
        return Quantity(self.si_value + other.si_value, self.dims, self.unit)

    def __sub__(self, other: "Quantity") -> "Quantity":
        if not isinstance(other, Quantity):
            return NotImplemented
        self._same_dims(other, "-")
        return Quantity(self.si_value - other.si_value, self.dims, self.unit)

    def __mul__(self, other: "Quantity | float | int") -> "Quantity":
        if isinstance(other, (int, float)) and not isinstance(other, bool):
            return Quantity(self.si_value * float(other), self.dims, self.unit)
        if isinstance(other, Quantity):
            return Quantity(self.si_value * other.si_value, _mul_dims(self.dims, other.dims))
        return NotImplemented

    def __rmul__(self, other: float | int) -> "Quantity":
        return self.__mul__(other)

    def __truediv__(self, other: "Quantity | float | int") -> "Quantity":
        if isinstance(other, (int, float)) and not isinstance(other, bool):
            if other == 0:
                raise ZeroDivisionError("Division by zero quantity scalar")
            return Quantity(self.si_value / float(other), self.dims, self.unit)
        if isinstance(other, Quantity):
            if other.si_value == 0:
                raise ZeroDivisionError("Division by zero quantity")
            return Quantity(self.si_value / other.si_value, _div_dims(self.dims, other.dims))
        return NotImplemented

    def __pow__(self, exponent: int) -> "Quantity":
        if not isinstance(exponent, int) or isinstance(exponent, bool):
            raise TypeError("Quantity exponent must be an integer")
        return Quantity(self.si_value**exponent, _pow_dims(self.dims, exponent))

    def is_dimensionless(self) -> bool:
        return self.dims == DIM_DIMENSIONLESS

    def as_dict(self, target_unit: str | None = None) -> dict[str, object]:
        if target_unit:
            return {"value": self.to(target_unit), "unit": target_unit, "dims": format_dims(self.dims)}
        return {"si_value": self.si_value, "unit": format_dims(self.dims), "dims": format_dims(self.dims)}


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a scalar value between compatible units."""
    return Quantity.from_unit(value, from_unit).to(to_unit)


def check_dimensional_match(unit_a: str, unit_b: str) -> dict[str, object]:
    """Check whether two unit strings represent the same physical dimension."""
    try:
        _, da = _lookup_unit(unit_a)
        _, db = _lookup_unit(unit_b)
    except DimensionalError as exc:
        return {"status": "failed", "compatible": False, "reason": str(exc)}
    ok = da == db
    return {
        "status": "passed" if ok else "failed",
        "compatible": ok,
        "dims_a": format_dims(da),
        "dims_b": format_dims(db),
        "reason": "Dimensions match." if ok else f"Mismatch: {format_dims(da)} vs {format_dims(db)}",
    }


def c_to_k(temp_c: float) -> float:
    return temp_c + 273.15


def k_to_c(temp_k: float) -> float:
    if temp_k < 0:
        raise ValueError("Absolute temperature in Kelvin cannot be negative")
    return temp_k - 273.15


def f_to_c(temp_f: float) -> float:
    return (temp_f - 32.0) * 5.0 / 9.0


def c_to_f(temp_c: float) -> float:
    return temp_c * 9.0 / 5.0 + 32.0


def f_to_k(temp_f: float) -> float:
    return c_to_k(f_to_c(temp_f))


_PARSE_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z°%*/^()_0-9-]+)?\s*$")


def parse_quantity(text: str) -> Quantity:
    """Parse strings like '12.5 kW' or '300 psi' into a Quantity."""
    match = _PARSE_RE.fullmatch(text)
    if not match:
        raise DimensionalError(f"Cannot parse quantity from {text!r}")
    val = float(match.group(1))
    unit = (match.group(2) or "1").strip()
    return Quantity.from_unit(val, unit)
