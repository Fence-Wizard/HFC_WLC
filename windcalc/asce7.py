"""ASCE 7-22 wind load calculations for freestanding fences and walls.

Implements velocity pressure (Eq. 26.10-1), the ground elevation
factor (Table 26.9-1), gust-effect factor, and force coefficients for
solid and porous freestanding walls per ASCE 7-22 Chapters 26 and 29.

Key ASCE 7-22 specifics implemented here
----------------------------------------
* Terrain exposure constants from Table 26.11-1 (revised in 7-22:
  alpha/zg changed and the Kz coefficient became 2.41).
* The wind directionality factor Kd is applied in the *force*
  equation (Section 29.3), not inside qz - this matches the 7-22
  restructuring.  The final design pressure is identical either way.
* Force coefficients Cf from Figure 29.3-1, Cases A and C, with
  bilinear interpolation on clearance ratio s/h and aspect ratio B/s.
* Porosity reduction factor ``1 - (1 - eps)^1.5`` from Figure 29.3-1
  Note 2 for walls/fences with openings.
* Case C end-zone force coefficients for posts near fence ends and
  corners of mostly-solid fences (eps > 0.7), including the
  ``(1.8 - s/h)`` reduction from Note 4.

References
----------
ASCE/SEI 7-22, *Minimum Design Loads and Associated Criteria
for Buildings and Other Structures*.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

# ── ASCE 7-22 Edition Tag ────────────────────────────────────────────
ASCE7_EDITION = "ASCE 7-22"

# ── Exposure parameters (ASCE 7-22 Table 26.11-1) ───────────────────
#   exposure: (alpha, zg_ft)
#   Revised in ASCE 7-22: B (7.0->7.5, 1200->3280), C (9.5->9.8,
#   900->2460), D (11.5, 700->1935).  Kz coefficient 2.01 -> 2.41.
_EXPOSURE_CONSTANTS: dict[str, tuple[float, float]] = {
    "B": (7.5, 3280.0),
    "C": (9.8, 2460.0),
    "D": (11.5, 1935.0),
}

_KZ_COEFF = 2.41  # ASCE 7-22 Table 26.10-1 footnote formula

# ── Wind directionality factor (ASCE 7-22 Table 26.6-1) ─────────────
#   "Solid freestanding walls, roof-mounted equipment, and solid
#   freestanding and attached signs" -> Kd = 0.85.
#   Per ASCE 7-22 this factor is applied in the force equation
#   (Section 29.3), not in qz.
KD_FENCE = 0.85

# ── Gust-effect factor for rigid structures (Section 26.11) ─────────
G_RIGID = 0.85

# ── ASD wind load factor (IBC 1605 / ASCE 7-22 Section 2.4) ─────────
# Mapped wind speeds are strength level; allowable-stress checks use
# the 0.6W load combination factor.
ASD_WIND_FACTOR = 0.6

# Service-level factor used for deflection (serviceability) checks.
# ASCE 7-22 Commentary CC.2.2 recommends a 10-year MRI wind for
# serviceability; 0.42 x (strength-level pressure) is the accepted
# approximation for non-hurricane regions.
SERVICE_WIND_FACTOR = 0.42

# ── Cf for solid freestanding walls (ASCE 7-22 Figure 29.3-1) ───────
# Cases A & B table: rows = clearance ratio s/h, cols = aspect ratio
# B/s, where B = wall length, s = wall height, h = height to top of
# wall.  A ground-mounted fence has s/h = 1.0.
_CF_BS_COLS: tuple[float, ...] = (
    0.05,
    0.1,
    0.2,
    0.5,
    1.0,
    2.0,
    4.0,
    5.0,
    10.0,
    20.0,
    30.0,
    45.0,
)
_CF_SH_ROWS: tuple[float, ...] = (0.16, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0)
_CF_CASE_A: dict[float, tuple[float, ...]] = {
    1.0: (1.80, 1.70, 1.65, 1.55, 1.45, 1.40, 1.35, 1.35, 1.30, 1.30, 1.30, 1.30),
    0.9: (1.85, 1.75, 1.70, 1.60, 1.55, 1.50, 1.45, 1.45, 1.40, 1.40, 1.40, 1.40),
    0.7: (1.90, 1.85, 1.75, 1.70, 1.65, 1.60, 1.60, 1.55, 1.55, 1.55, 1.55, 1.55),
    0.5: (1.95, 1.85, 1.80, 1.75, 1.75, 1.70, 1.70, 1.70, 1.70, 1.70, 1.70, 1.75),
    0.3: (1.95, 1.90, 1.85, 1.80, 1.80, 1.80, 1.80, 1.80, 1.80, 1.85, 1.85, 1.85),
    0.2: (1.95, 1.90, 1.85, 1.80, 1.80, 1.80, 1.80, 1.80, 1.85, 1.90, 1.90, 1.95),
    0.16: (1.95, 1.90, 1.85, 1.85, 1.80, 1.80, 1.85, 1.85, 1.85, 1.90, 1.90, 1.95),
}

# Case C, region "0 to s" from the windward edge (governs the end /
# corner posts of long mostly-solid fences).  (B/s, Cf) pairs.
_CF_CASE_C_END: tuple[tuple[float, float], ...] = (
    (2.0, 2.25),
    (3.0, 2.60),
    (4.0, 2.90),
    (5.0, 3.10),
    (6.0, 3.30),
    (7.0, 3.40),
    (8.0, 3.55),
    (9.0, 3.65),
    (10.0, 3.75),
    (13.0, 4.00),
    (45.0, 4.30),
)

# Cf for a long ground-mounted solid fence (B/s >= 10, s/h = 1).
CF_SOLID_LONG_FENCE = 1.30

# Solidity threshold above which a fence behaves as a "solid wall
# with openings" for the Case C end-zone and resultant-height rules.
SOLID_FENCE_SOLIDITY = 0.7

# Resultant height factors (fraction of height where the wind force
# resultant acts).  For solid walls on grade the pressure resultant
# is above mid-height (~0.55h); open fences use the mid-height of the
# uniform pressure prism.
LEVER_ARM_FACTOR_SOLID = 0.55
LEVER_ARM_FACTOR_OPEN = 0.50


# ── Fence Types ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class FenceTypeInfo:
    """Definition of a fence type with its solidity ratio."""

    key: str
    label: str
    solidity: float
    description: str


FENCE_TYPES: dict[str, FenceTypeInfo] = {
    "chain_link_open": FenceTypeInfo(
        key="chain_link_open",
        label="Open Chain Link",
        solidity=0.35,
        description=("Standard chain link fabric, no screen or slats. Approximately 35% solid."),
    ),
    "chain_link_windscreen_50": FenceTypeInfo(
        key="chain_link_windscreen_50",
        label="Chain Link w/ 50% Windscreen",
        solidity=0.50,
        description="Chain link with 50% windscreen mesh.",
    ),
    "chain_link_windscreen_80": FenceTypeInfo(
        key="chain_link_windscreen_80",
        label="Chain Link w/ 80% Windscreen",
        solidity=0.80,
        description="Chain link with 80% privacy windscreen.",
    ),
    "chain_link_slats": FenceTypeInfo(
        key="chain_link_slats",
        label="Chain Link w/ Privacy Slats",
        solidity=0.85,
        description=("Chain link with vertical privacy slats. Approximately 85% solid."),
    ),
    "ornamental_picket": FenceTypeInfo(
        key="ornamental_picket",
        label="Ornamental / Steel Picket",
        solidity=0.30,
        description=(
            "Ornamental steel or aluminum picket fence. "
            "Approximately 30% solid (verify with panel drawings)."
        ),
    ),
    "solid_panel": FenceTypeInfo(
        key="solid_panel",
        label="Solid Panel (Wood / Vinyl / Metal)",
        solidity=1.0,
        description="Solid fence panel. 100% solid.",
    ),
}


# ── Core Calculation Functions ───────────────────────────────────────


def compute_kz(height_ft: float, exposure: str) -> float:
    """Velocity pressure exposure coefficient Kz.

    Per ASCE 7-22 Table 26.10-1::

        Kz = 2.41 * (z / zg) ^ (2 / alpha)

    For z <= 15 ft, use z = 15 ft (table minimum).  Terrain constants
    alpha and zg from Table 26.11-1 (revised in ASCE 7-22).

    Parameters
    ----------
    height_ft : float
        Height above ground level in feet.
    exposure : str
        Exposure category: ``"B"``, ``"C"``, or ``"D"``.

    Returns
    -------
    float
        Dimensionless Kz coefficient.

    Raises
    ------
    KeyError
        If *exposure* is not B, C, or D.
    """
    alpha, zg = _EXPOSURE_CONSTANTS[exposure.upper()]
    z = min(max(height_ft, 15.0), zg)
    return float(_KZ_COEFF * (z / zg) ** (2.0 / alpha))


def compute_ke(ground_elevation_ft: float | None) -> float:
    """Ground elevation factor Ke per ASCE 7-22 Table 26.9-1, Note 2.

    ``Ke = e^(-0.0000362 * z_g)`` where z_g is the ground elevation
    above sea level in feet.  Taking Ke = 1.0 is always permitted
    (conservative); values are clamped at 1.0 so below-sea-level
    sites do not reduce conservatism.
    """
    if ground_elevation_ft is None or ground_elevation_ft <= 0:
        return 1.0
    return round(min(math.exp(-0.0000362 * ground_elevation_ft), 1.0), 4)


def compute_qz(
    wind_speed_mph: float,
    height_ft: float,
    exposure: str,
    kzt: float = 1.0,
    ke: float = 1.0,
) -> float:
    """Velocity pressure qz in pounds per square foot (psf).

    Per ASCE 7-22 Eq. 26.10-1::

        qz = 0.00256 * Kz * Kzt * Ke * V^2

    .. note::
        Per the ASCE 7-22 restructuring, the directionality factor Kd
        is **not** part of qz; it is applied in the force equation
        (``F = qh * G * Cf * Kd * As``, Section 29.3).

    Parameters
    ----------
    wind_speed_mph : float
        Basic wind speed V in mph (3-second gust at 33 ft,
        strength level).
    height_ft : float
        Reference height in feet.
    exposure : str
        Exposure category (B, C, or D).
    kzt : float
        Topographic factor (Section 26.8). 1.0 for flat terrain.
    ke : float
        Ground elevation factor (Table 26.9-1). 1.0 at sea level.

    Returns
    -------
    float
        Velocity pressure in psf (strength level).
    """
    kz = compute_kz(height_ft, exposure)
    return 0.00256 * kz * kzt * ke * wind_speed_mph**2


def porosity_reduction_factor(solidity: float) -> float:
    """Porosity reduction factor per ASCE 7-22 Figure 29.3-1, Note 2.

    ``R = 1 - (1 - eps)^1.5`` where eps is the solidity ratio.

    The note formally applies to walls/signs with openings up to 30%
    (eps >= 0.7).  Applying the same factor to more-open fences
    (e.g. chain link, eps ~ 0.35) is conservative relative to the
    open-sign / lattice-framework method of Section 29.4 and is the
    common fence-industry adaptation.
    """
    eps = min(max(solidity, 0.0), 1.0)
    return float(1.0 - (1.0 - eps) ** 1.5)


def _interp_1d(x: float, pts: tuple[tuple[float, float], ...]) -> float:
    """Linear interpolation with end clamping over sorted (x, y) pairs."""
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x_lo, y_lo), (x_hi, y_hi) in itertools.pairwise(pts):
        if x_lo <= x <= x_hi:
            t = (x - x_lo) / (x_hi - x_lo)
            return y_lo + t * (y_hi - y_lo)
    return pts[-1][1]  # pragma: no cover


def compute_cf_case_a(
    aspect_ratio_bs: float | None = None,
    clearance_ratio_sh: float = 1.0,
) -> float:
    """Force coefficient Cf for a solid freestanding wall, Case A.

    Per ASCE 7-22 Figure 29.3-1 (Cases A & B share the same Cf table;
    Case B only relocates the resultant and does not govern typical
    fence post design).  Bilinear interpolation on B/s and s/h per
    Note 5.

    Parameters
    ----------
    aspect_ratio_bs : float or None
        B/s where B = fence run length and s = fence height.
        ``None`` assumes a long fence run (B/s >= 10, Cf = 1.30 at
        s/h = 1).
    clearance_ratio_sh : float
        s/h clearance ratio.  Ground-mounted fences have s/h = 1.0.

    Returns
    -------
    float
        Cf for a solid wall (before any porosity reduction).
    """
    sh = min(max(clearance_ratio_sh, _CF_SH_ROWS[0]), 1.0)
    bs = 45.0 if aspect_ratio_bs is None else min(max(aspect_ratio_bs, 0.05), 45.0)

    def row_value(sh_key: float) -> float:
        row = _CF_CASE_A[sh_key]
        pts = tuple(zip(_CF_BS_COLS, row, strict=True))
        return _interp_1d(bs, pts)

    # Find bounding s/h rows
    lo = _CF_SH_ROWS[0]
    hi = _CF_SH_ROWS[-1]
    for r in _CF_SH_ROWS:
        if r <= sh:
            lo = r
        if r >= sh:
            hi = r
            break
    v_lo = row_value(lo)
    if hi == lo:
        return round(v_lo, 4)
    v_hi = row_value(hi)
    t = (sh - lo) / (hi - lo)
    return round(v_lo + t * (v_hi - v_lo), 4)


def compute_cf_case_c_end(
    aspect_ratio_bs: float,
    clearance_ratio_sh: float = 1.0,
) -> float | None:
    """Case C end-zone force coefficient (region 0 to s from the edge).

    Per ASCE 7-22 Figure 29.3-1, Case C must be considered for
    B/s >= 2 and produces substantially higher local pressures within
    one wall-height of the windward end - this is what governs
    terminal and corner posts of long, mostly solid fences.

    Note 4: for s/h > 0.8 the tabulated values are multiplied by the
    reduction factor ``(1.8 - s/h)`` (= 0.8 for a ground-mounted
    fence with s/h = 1).

    Returns ``None`` when Case C does not apply (B/s < 2).
    """
    if aspect_ratio_bs is None or aspect_ratio_bs < 2.0:
        return None
    cf = _interp_1d(min(aspect_ratio_bs, 45.0), _CF_CASE_C_END)
    sh = min(max(clearance_ratio_sh, 0.0), 1.0)
    if sh > 0.8:
        cf *= 1.8 - sh
    return round(cf, 4)


def compute_cf_solid(aspect_ratio_bs: float | None = None) -> float:
    """Cf for a solid ground-mounted wall (s/h = 1), Case A.

    Retained for backward compatibility; see :func:`compute_cf_case_a`.
    """
    return compute_cf_case_a(aspect_ratio_bs, clearance_ratio_sh=1.0)


def compute_cf(
    solidity: float,
    aspect_ratio_bs: float | None = None,
) -> float:
    """Net force coefficient: Case A Cf x porosity reduction factor.

    ``Cf_net = Cf_solid * (1 - (1 - eps)^1.5)`` applied to the gross
    fence area (ASCE 7-22 Figure 29.3-1, Note 2).
    """
    cf_solid = compute_cf_case_a(aspect_ratio_bs)
    return cf_solid * porosity_reduction_factor(solidity)


@dataclass(frozen=True)
class DesignPressureResult:
    """Container for the full ASCE 7-22 design pressure breakdown."""

    design_pressure_psf: float
    qz_psf: float
    kz: float
    kzt: float
    ke: float
    kd: float
    g: float
    cf_solid: float
    porosity_reduction: float
    cf: float
    solidity: float
    fence_type: str
    # End-zone (Case C) values; None when Case C does not apply.
    cf_end: float | None = None
    design_pressure_end_psf: float | None = None
    # Height of the wind force resultant as a fraction of fence height.
    lever_arm_factor: float = LEVER_ARM_FACTOR_OPEN
    asd_wind_factor: float = ASD_WIND_FACTOR
    asce7_edition: str = ASCE7_EDITION


def compute_design_pressure(
    wind_speed_mph: float,
    height_ft: float,
    exposure: str,
    solidity: float,
    kzt: float = 1.0,
    fence_type: str = "chain_link_open",
    aspect_ratio_bs: float | None = None,
    ground_elevation_ft: float | None = None,
) -> DesignPressureResult:
    """Full design wind pressure on a fence surface (strength level).

    Combines all ASCE 7-22 factors::

        qz = 0.00256 * Kz * Kzt * Ke * V^2      (Eq. 26.10-1)
        p  = qz * G * Cf * Kd                   (Section 29.3)

    with ``Cf = Cf_caseA(B/s, s/h=1) * (1 - (1 - eps)^1.5)``.

    For mostly solid fences (eps > 0.7) with B/s >= 2 the Case C
    end-zone pressure is also computed; it applies within one fence
    height of free ends and corners and governs terminal post design.

    Parameters
    ----------
    wind_speed_mph : float
        Basic wind speed V in mph (strength level, from the ASCE 7-22
        wind maps for the project risk category).
    height_ft : float
        Fence height in feet.
    exposure : str
        Exposure category (B, C, or D).
    solidity : float
        Solidity ratio (0.0 to 1.0).
    kzt : float
        Topographic factor (default 1.0).
    fence_type : str
        Fence type key for documentation.
    aspect_ratio_bs : float or None
        Optional B/s ratio. ``None`` = long fence run.
    ground_elevation_ft : float or None
        Ground elevation above sea level for Ke. ``None`` = 1.0.

    Returns
    -------
    DesignPressureResult
        Dataclass with design pressure and all intermediate values.
    """
    kz = compute_kz(height_ft, exposure)
    ke = compute_ke(ground_elevation_ft)
    qz = compute_qz(wind_speed_mph, height_ft, exposure, kzt, ke)

    cf_solid = compute_cf_case_a(aspect_ratio_bs)
    reduction = porosity_reduction_factor(solidity)
    cf = cf_solid * reduction
    pressure = qz * G_RIGID * cf * KD_FENCE

    is_solid = solidity > SOLID_FENCE_SOLIDITY
    lever = LEVER_ARM_FACTOR_SOLID if is_solid else LEVER_ARM_FACTOR_OPEN

    cf_end: float | None = None
    pressure_end: float | None = None
    if is_solid and aspect_ratio_bs is not None:
        cf_end_solid = compute_cf_case_c_end(aspect_ratio_bs)
        if cf_end_solid is not None:
            cf_end = round(cf_end_solid * reduction, 4)
            pressure_end = round(qz * G_RIGID * cf_end * KD_FENCE, 2)

    return DesignPressureResult(
        design_pressure_psf=round(pressure, 2),
        qz_psf=round(qz, 2),
        kz=round(kz, 4),
        kzt=kzt,
        ke=ke,
        kd=KD_FENCE,
        g=G_RIGID,
        cf_solid=round(cf_solid, 3),
        porosity_reduction=round(reduction, 3),
        cf=round(cf, 3),
        solidity=solidity,
        fence_type=fence_type,
        cf_end=cf_end,
        design_pressure_end_psf=pressure_end,
        lever_arm_factor=lever,
    )


__all__ = [
    "ASCE7_EDITION",
    "ASD_WIND_FACTOR",
    "CF_SOLID_LONG_FENCE",
    "FENCE_TYPES",
    "G_RIGID",
    "KD_FENCE",
    "LEVER_ARM_FACTOR_OPEN",
    "LEVER_ARM_FACTOR_SOLID",
    "SERVICE_WIND_FACTOR",
    "SOLID_FENCE_SOLIDITY",
    "DesignPressureResult",
    "FenceTypeInfo",
    "compute_cf",
    "compute_cf_case_a",
    "compute_cf_case_c_end",
    "compute_cf_solid",
    "compute_design_pressure",
    "compute_ke",
    "compute_kz",
    "compute_qz",
    "porosity_reduction_factor",
]
