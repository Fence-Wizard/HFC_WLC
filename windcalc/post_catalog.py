"""Post type catalog, section capacities, and spacing limits.

This module contains:

- ``POST_TYPES``: catalog of available post sections with dimensions,
  section properties, and footing defaults.
- Section capacity per AISC 360 Chapter F8 (round HSS / pipe in
  flexure) including local buckling classification, with allowable
  strength ``Mn / omega`` (ASD, omega = 1.67).
- Approximate section properties for roll-formed C-shape posts
  (thin-wall channel model with a 0.85 effective-section factor;
  conservative, ignores stiffening lips).
- Capacity-based maximum post spacing (bending + deflection).
- Legacy CF1/CF2/CF3 manufacturer spacing factors (retained for
  backward compatibility only - the engine now uses tabulated CSV
  data when present, falling back to the structural capacity method).
"""

from __future__ import annotations

import csv
import itertools
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from windcalc.asce7 import ASD_WIND_FACTOR, SERVICE_WIND_FACTOR

PostGroup = Literal["IA_REG", "IA_HIGH", "IC_PIPE", "II_CSHAPE"]

# Steel constants
E_STEEL_PSI = 29_000_000.0
OMEGA_BENDING = 1.67  # AISC 360 ASD safety factor for flexure


@dataclass
class PostType:
    key: str  # internal key (used in forms / engine)
    label: str  # what PM sees
    group: PostGroup  # Cf1 group
    od_in: float | None = None  # outer diameter (pipe) OR None for C-shapes
    wall_in: float | None = None  # wall thickness (pipe)
    height_base_ft: float = 0.0  # height used in your tabulated spacing S_table
    spacing_base_ft: float = 0.0  # S_table: base spacing from your manual
    fy_ksi: float = 50.0  # yield strength (30 or 50 typically)
    section_modulus_in3: float | None = None  # explicit override (e.g. mfr data)
    table_label: str | None = None  # exact label used in the CSV tables
    footing_diameter_in: float | None = None  # default footing diameter
    footing_embedment_in: float | None = None  # default embedment depth
    # C-shape geometry (roll-formed channel): depth is the dimension
    # parallel to the wind (strong-axis bending).
    depth_in: float | None = None
    flange_in: float | None = None
    thickness_in: float | None = None


# ── Post Catalog ─────────────────────────────────────────────────────
# All pipe dimensions per ASTM F1083 "Standard Specification for Pipe,
# Steel, Hot-Dipped Zinc-Coated (Galvanized) Welded, for Fence
# Framework" - Group IC (Heavy Industrial / Commercial).
#
# Yield strength Fy = 50 ksi per ASTM F1083 Group IC.
# OD and minimum wall thickness from ASTM F1083 Table 1 / CLFMI
# (Chain Link Fence Manufacturers Institute) reference tables.

POST_TYPES: dict[str, PostType] = {
    # ── Schedule 20 pipe posts (ASTM F1043 Group IA) ──────────────
    # Lighter wall, Fy = 30 ksi.  Common for residential and light
    # commercial chain-link where wind loads are moderate.
    "1_5_8_SS20": PostType(
        key="1_5_8_SS20",
        label='1-5/8" SS20',
        group="IA_REG",
        od_in=1.660,
        wall_in=0.065,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=8.0,
        footing_embedment_in=24.0,
    ),
    "1_7_8_SS20": PostType(
        key="1_7_8_SS20",
        label='1-7/8" SS20',
        group="IA_REG",
        od_in=1.900,
        wall_in=0.065,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=8.0,
        footing_embedment_in=24.0,
    ),
    "2_3_8_SS20": PostType(
        key="2_3_8_SS20",
        label='2-3/8" SS20',
        group="IA_REG",
        od_in=2.375,
        wall_in=0.065,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
    ),
    "2_7_8_SS20": PostType(
        key="2_7_8_SS20",
        label='2-7/8" SS20',
        group="IA_REG",
        od_in=2.875,
        wall_in=0.065,
        height_base_ft=6.0,
        spacing_base_ft=10.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=10.0,
        footing_embedment_in=30.0,
    ),
    "3_1_2_SS20": PostType(
        key="3_1_2_SS20",
        label='3-1/2" SS20',
        group="IA_REG",
        od_in=3.500,
        wall_in=0.065,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=12.0,
        footing_embedment_in=30.0,
    ),
    "4_0_SS20": PostType(
        key="4_0_SS20",
        label='4" SS20',
        group="IA_REG",
        od_in=4.000,
        wall_in=0.075,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=30.0,
        table_label=None,
        footing_diameter_in=14.0,
        footing_embedment_in=36.0,
    ),
    # ── Commercial chain-link pipe posts (ASTM F1083 Group IC) ────
    "1_7_8_PIPE": PostType(
        key="1_7_8_PIPE",
        label='1-7/8" SS40',
        group="IC_PIPE",
        od_in=1.900,
        wall_in=0.120,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        table_label='1 7/8"',
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
    ),
    "2_3_8_SS40": PostType(
        key="2_3_8_SS40",
        label='2-3/8" SS40',
        group="IC_PIPE",
        od_in=2.375,
        wall_in=0.130,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        table_label='2 3/8"',
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
    ),
    "2_7_8_SS40": PostType(
        key="2_7_8_SS40",
        label='2-7/8" SS40',
        group="IC_PIPE",
        od_in=2.875,
        wall_in=0.160,
        height_base_ft=6.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label='2 7/8"',
        footing_diameter_in=12.0,
        footing_embedment_in=30.0,
    ),
    "3_1_2_SS40": PostType(
        key="3_1_2_SS40",
        label='3-1/2" SS40',
        group="IC_PIPE",
        od_in=3.500,
        wall_in=0.160,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label='3 1/2"',
        footing_diameter_in=16.0,
        footing_embedment_in=36.0,
    ),
    "4_0_PIPE": PostType(
        key="4_0_PIPE",
        label='4" SS40',
        group="IC_PIPE",
        od_in=4.000,
        wall_in=0.160,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label='4"',
        footing_diameter_in=18.0,
        footing_embedment_in=42.0,
    ),
    "6_5_8_PIPE": PostType(
        key="6_5_8_PIPE",
        label='6-5/8" SS40',
        group="IC_PIPE",
        od_in=6.625,
        wall_in=0.280,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label='6 5/8"',
        footing_diameter_in=24.0,
        footing_embedment_in=48.0,
    ),
    "8_5_8_PIPE": PostType(
        key="8_5_8_PIPE",
        label='8-5/8" SS40',
        group="IC_PIPE",
        od_in=8.625,
        wall_in=0.322,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label='8 5/8"',
        footing_diameter_in=30.0,
        footing_embedment_in=54.0,
    ),
    # ── Schedule 80 pipe (heavier wall, high-security) ──────────
    # Standard NPS Schedule 80 wall thicknesses.  Same OD as SS40
    # but thicker wall = higher section modulus and bending capacity.
    "2_3_8_S80": PostType(
        key="2_3_8_S80",
        label='2-3/8" Sch80',
        group="IC_PIPE",
        od_in=2.375,
        wall_in=0.218,
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        table_label=None,
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
    ),
    "2_7_8_S80": PostType(
        key="2_7_8_S80",
        label='2-7/8" Sch80',
        group="IC_PIPE",
        od_in=2.875,
        wall_in=0.276,
        height_base_ft=6.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label=None,
        footing_diameter_in=12.0,
        footing_embedment_in=30.0,
    ),
    "3_1_2_S80": PostType(
        key="3_1_2_S80",
        label='3-1/2" Sch80',
        group="IC_PIPE",
        od_in=3.500,
        wall_in=0.300,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label=None,
        footing_diameter_in=16.0,
        footing_embedment_in=36.0,
    ),
    "4_0_S80": PostType(
        key="4_0_S80",
        label='4" Sch80',
        group="IC_PIPE",
        od_in=4.000,
        wall_in=0.318,
        height_base_ft=8.0,
        spacing_base_ft=10.0,
        fy_ksi=50.0,
        table_label=None,
        footing_diameter_in=18.0,
        footing_embedment_in=42.0,
    ),
    # ── C-shapes (Group II, roll-formed per ASTM F1043) ───────────
    # Section properties are computed from a thin-wall channel model
    # with a 0.85 effective-section factor (conservative; stiffening
    # lips and corner radii are ignored).  Replace with certified
    # manufacturer values via ``section_modulus_in3`` when available.
    "C_1_7_8_X_1_5_8_X_105": PostType(
        key="C_1_7_8_X_1_5_8_X_105",
        label='1 7/8" x 1 5/8" x .105" C-Shape',
        group="II_CSHAPE",
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        section_modulus_in3=None,
        table_label='1 7/8" x 1 5/8" x .105',
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
        depth_in=1.875,
        flange_in=1.625,
        thickness_in=0.105,
    ),
    "C_1_7_8_X_1_5_8_X_121": PostType(
        key="C_1_7_8_X_1_5_8_X_121",
        label='1 7/8" x 1 5/8" x .121" C-Shape',
        group="II_CSHAPE",
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        section_modulus_in3=None,
        table_label='1 7/8" x 1 5/8" x .121',
        footing_diameter_in=10.0,
        footing_embedment_in=24.0,
        depth_in=1.875,
        flange_in=1.625,
        thickness_in=0.121,
    ),
    "C_2_1_4_X_1_5_8_X_121": PostType(
        key="C_2_1_4_X_1_5_8_X_121",
        label='2 1/4" x 1 5/8" x .121" C-Shape',
        group="II_CSHAPE",
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        section_modulus_in3=None,
        table_label='2 1/4" x 1 5/8" x .121',
        footing_diameter_in=12.0,
        footing_embedment_in=30.0,
        depth_in=2.25,
        flange_in=1.625,
        thickness_in=0.121,
    ),
    "C_3_1_4_X_2_1_2_X_130": PostType(
        key="C_3_1_4_X_2_1_2_X_130",
        label='3 1/4" x 2 1/2" x .130" C-Shape',
        group="II_CSHAPE",
        height_base_ft=6.0,
        spacing_base_ft=8.0,
        fy_ksi=50.0,
        section_modulus_in3=None,
        table_label='3 1/4" x 2 1/2" x .130',
        footing_diameter_in=14.0,
        footing_embedment_in=36.0,
        depth_in=3.25,
        flange_in=2.5,
        thickness_in=0.130,
    ),
}

# ── Manufacturer Spacing Factor Tables (LEGACY) ──────────────────────
# These are NOT ASCE 7 force coefficients.  They are manufacturer-
# derived correction factors used to compute max allowable post
# spacing from a base tabulated value.  Retained for backward
# compatibility; the engine now prefers CSV tables, then the
# structural capacity method (:func:`compute_max_spacing_structural`).

CF1_TABLE = {
    "IA_REG": [
        (105.0, 2.2),
        (110.0, 2.0),
        (120.0, 1.7),
        (130.0, 1.4),
    ],
    "IA_HIGH": [
        (105.0, 3.7),
        (110.0, 3.4),
        (120.0, 2.8),
        (130.0, 2.4),
    ],
    "IC_PIPE": [
        (105.0, 3.1),
        (110.0, 2.8),
        (120.0, 2.4),
        (130.0, 2.0),
    ],
    "II_CSHAPE": [
        (105.0, 3.1),
        (110.0, 2.8),
        (120.0, 2.4),
        (130.0, 2.0),
    ],
}

EXPOSURE_CF2 = {
    "B": 1.0,
    "C": 0.69,
    "D": 0.57,
}

DEFAULT_CF3 = 1.0


def get_cf1(group: PostGroup, wind_speed_mph: float) -> float:
    """Interpolate legacy manufacturer Cf1 spacing factor.

    .. deprecated:: 0.3.0
        Use :func:`compute_max_spacing_structural` instead.
    """
    import warnings as _warnings

    table = CF1_TABLE[group]
    table = sorted(table, key=lambda t: t[0])

    if wind_speed_mph <= table[0][0]:
        return table[0][1]
    if wind_speed_mph >= table[-1][0]:
        if wind_speed_mph > table[-1][0] + 5:
            _warnings.warn(
                f"Wind speed {wind_speed_mph} mph exceeds manufacturer Cf1 "
                f"table range (max {table[-1][0]} mph). Spacing limit is "
                "clamped and may be non-conservative.",
                stacklevel=2,
            )
        return table[-1][1]

    for (ws_lo, cf_lo), (ws_hi, cf_hi) in itertools.pairwise(table):
        if ws_lo <= wind_speed_mph <= ws_hi:
            t = (wind_speed_mph - ws_lo) / (ws_hi - ws_lo)
            return cf_lo + t * (cf_hi - cf_lo)

    return table[-1][1]


def compute_max_spacing_cf(
    post_key: str,
    wind_speed_mph: float,
    exposure: str,
    cf3: float = DEFAULT_CF3,
) -> float:
    """Legacy Cf1/Cf2 spacing method.

    .. deprecated:: 0.3.0
        Use :func:`compute_max_spacing_structural` instead.
    """
    post = POST_TYPES[post_key]

    cf1 = get_cf1(post.group, wind_speed_mph)
    cf2 = EXPOSURE_CF2[exposure]
    s_table = post.spacing_base_ft

    return s_table * cf1 * cf2 * cf3


# ── Section Properties ───────────────────────────────────────────────


def section_modulus_pipe(od_in: float, wall_in: float) -> float:
    """Elastic section modulus S (in^3) for a hollow circular tube."""
    D = od_in  # noqa: N806
    t = wall_in
    d = D - 2 * t
    return math.pi * (D**4 - d**4) / (32 * D)


def plastic_section_modulus_pipe(od_in: float, wall_in: float) -> float:
    """Plastic section modulus Z (in^3) for a hollow circular tube.

    ``Z = (D^3 - d^3) / 6``
    """
    D = od_in  # noqa: N806
    d = D - 2 * wall_in
    return (D**3 - d**3) / 6.0


def moment_of_inertia_pipe(od_in: float, wall_in: float) -> float:
    """Moment of inertia I (in^4) for a hollow circular tube."""
    d_outer = od_in
    d_inner = od_in - 2 * wall_in
    return math.pi * (d_outer**4 - d_inner**4) / 64.0


# Effective-section knockdown for roll-formed C-shapes (accounts for
# ignored lips/corner radii and cold-formed local buckling).
C_SHAPE_EFFECTIVE_FACTOR = 0.85


def channel_section_properties_approx(
    depth_in: float,
    flange_in: float,
    thickness_in: float,
    effective_factor: float = C_SHAPE_EFFECTIVE_FACTOR,
) -> tuple[float, float]:
    """Approximate (Ix, Sx) for a roll-formed channel, strong axis.

    Thin-wall midline model: web of height (D - t) plus two flange
    areas lumped at +/- (D - t)/2.  Stiffening lips are ignored and an
    effective-section factor is applied, which keeps the result
    conservative for cold-formed fence posts.

    Returns
    -------
    tuple[float, float]
        ``(Ix_in4, Sx_in3)`` (already reduced by *effective_factor*).
    """
    t = thickness_in
    hw = depth_in - t  # midline web height
    bf = max(flange_in - t / 2.0, 0.0)  # midline flange length

    i_web = t * hw**3 / 12.0
    i_flanges = 2.0 * (bf * t) * (hw / 2.0) ** 2
    ix = (i_web + i_flanges) * effective_factor
    sx = ix / (depth_in / 2.0)
    return (ix, sx)


def post_section_properties(post: PostType) -> tuple[float, float, float] | None:
    """Return ``(S_in3, Z_in3, I_in4)`` for a post, or None if unknown.

    For C-shapes the elastic modulus is used in place of Z (no plastic
    redistribution is taken for cold-formed open sections).  When a
    certified ``section_modulus_in3`` override is present it replaces
    the computed value.
    """
    if post.od_in is not None and post.wall_in is not None:
        s = section_modulus_pipe(post.od_in, post.wall_in)
        z = plastic_section_modulus_pipe(post.od_in, post.wall_in)
        i = moment_of_inertia_pipe(post.od_in, post.wall_in)
        return (s, z, i)
    if post.depth_in and post.flange_in and post.thickness_in:
        ix, sx = channel_section_properties_approx(post.depth_in, post.flange_in, post.thickness_in)
        if post.section_modulus_in3 is not None:
            sx = post.section_modulus_in3
            ix = sx * post.depth_in / 2.0
        return (sx, sx, ix)
    if post.section_modulus_in3 is not None:
        s = post.section_modulus_in3
        c_in = (post.depth_in / 2.0) if post.depth_in else 1.0
        return (s, s, s * c_in)
    return None


# ── Flexural Capacity (AISC 360 Chapter F8 - round HSS / pipe) ──────


def nominal_moment_pipe_lb_in(
    od_in: float,
    wall_in: float,
    fy_ksi: float,
) -> tuple[float, str]:
    """Nominal flexural strength Mn (lb-in) per AISC 360-22 F8.

    Classification per Table B4.1b for round HSS in flexure:

    - compact:    D/t <= 0.07 E/Fy   -> Mn = Mp = Fy * Z
    - noncompact: D/t <= 0.31 E/Fy   -> Mn = (0.021 E / (D/t) + Fy) * S
    - slender:    otherwise          -> Mn = Fcr * S, Fcr = 0.33 E/(D/t)

    Returns
    -------
    tuple[float, str]
        ``(Mn_lb_in, classification)``
    """
    fy_psi = fy_ksi * 1000.0
    dt = od_in / wall_in
    s = section_modulus_pipe(od_in, wall_in)
    z = plastic_section_modulus_pipe(od_in, wall_in)
    mp = fy_psi * z

    lambda_p = 0.07 * E_STEEL_PSI / fy_psi
    lambda_r = 0.31 * E_STEEL_PSI / fy_psi

    if dt <= lambda_p:
        return (mp, "compact")
    if dt <= lambda_r:
        mn = (0.021 * E_STEEL_PSI / dt + fy_psi) * s
        return (min(mn, mp), "noncompact")
    fcr = 0.33 * E_STEEL_PSI / dt
    return (min(fcr * s, mp), "slender")


def allowable_moment_lb_in(post: PostType) -> float | None:
    """Allowable flexural strength Mn / omega (lb-in, ASD).

    Pipes use AISC 360 F8 (plastic capacity when compact).  C-shapes
    use the elastic section modulus with Fy (no plastic
    redistribution), which is conservative for cold-formed channels.

    Returns ``None`` when no section geometry is available.
    """
    if post.od_in is not None and post.wall_in is not None:
        mn, _cls = nominal_moment_pipe_lb_in(post.od_in, post.wall_in, post.fy_ksi)
        return mn / OMEGA_BENDING

    props = post_section_properties(post)
    if props is None:
        return None
    s_in3, _z, _i = props
    fy_psi = post.fy_ksi * 1000.0
    return fy_psi * s_in3 / OMEGA_BENDING


def bending_capacity_lb_in(
    S_in3: float,  # noqa: N803
    fy_ksi: float,
    omega: float = OMEGA_BENDING,
) -> float:
    """Elastic allowable moment in lb-in (legacy helper).

    ``M_allow = Fy * S / omega``.  Prefer :func:`allowable_moment_lb_in`
    which uses the full AISC F8 capacity.
    """
    fy_psi = fy_ksi * 1000.0
    return (fy_psi * S_in3) / omega


def compute_moment_check(
    post_key: str,
    height_ft: float,
    load_per_post_lb: float,
    lever_arm_factor: float = 0.5,
    asd_factor: float = ASD_WIND_FACTOR,
) -> tuple[float, float, bool]:
    """Check bending demand vs allowable for a post (ASD).

    The post is a cantilever fixed at grade.  The wind force resultant
    acts at ``lever_arm_factor * height`` above grade (0.5 for open
    fences with uniform pressure; 0.55 for solid walls per ASCE 7-22
    Figure 29.3-1 commentary).

    Wind loads from the ASCE 7-22 maps are strength level, so the
    ASD demand applies the 0.6W load combination factor::

        M_a = 0.6 * P * (lever_arm_factor * h)

    Allowable strength is ``Mn / omega`` with Mn per AISC 360 F8
    (plastic capacity for compact pipe).

    Parameters
    ----------
    post_key : str
        Catalog key.
    height_ft : float
        Post height above grade (ft).
    load_per_post_lb : float
        Strength-level tributary wind force on the post (lb).
    lever_arm_factor : float
        Resultant height as a fraction of post height.
    asd_factor : float
        ASD wind load factor (default 0.6 per IBC/ASCE 7 ASD combos).

    Returns
    -------
    tuple[float, float, bool]
        ``(M_demand_lb_in, M_allow_lb_in, is_ok)`` - demand at ASD
        level.  Returns ``(0, 0, True)`` when the section is unknown.
    """
    post = POST_TYPES[post_key]

    m_allow = allowable_moment_lb_in(post)
    if m_allow is None or m_allow <= 0:
        return (0.0, 0.0, True)

    lever_arm_in = lever_arm_factor * height_ft * 12.0
    m_demand = asd_factor * load_per_post_lb * lever_arm_in

    return (m_demand, m_allow, m_demand <= m_allow)


def compute_deflection_check(
    post_key: str,
    height_ft: float,
    load_per_post_lb: float,
    deflection_limit_ratio: float = 60.0,
    service_factor: float = SERVICE_WIND_FACTOR,
) -> tuple[float, float, bool]:
    """Check post tip deflection under service-level wind.

    Cantilever with uniformly distributed load::

        delta_max = P_service * L^3 / (8 * E * I)

    where ``P_service = service_factor * P_strength`` (default 0.6W,
    the ASD-level wind; ASCE 7-22 Commentary CC.2 permits ~0.42W for a
    10-year MRI serviceability check).

    Parameters
    ----------
    post_key : str
        Catalog key for the post.
    height_ft : float
        Post height above grade in feet.
    load_per_post_lb : float
        Strength-level tributary wind force on the post (lb).
    deflection_limit_ratio : float
        Allowable deflection = L / ratio. Default 60 (L/60).
    service_factor : float
        Factor applied to the strength-level wind force.

    Returns
    -------
    tuple[float, float, bool]
        ``(deflection_in, allowable_in, is_ok)``
    """
    post = POST_TYPES[post_key]

    props = post_section_properties(post)
    if props is None:
        return (0.0, 0.0, True)
    _s, _z, i_in4 = props
    if i_in4 <= 0:
        return (0.0, 0.0, True)

    L_in = height_ft * 12.0  # noqa: N806
    p_service = service_factor * load_per_post_lb

    delta = p_service * L_in**3 / (8.0 * E_STEEL_PSI * i_in4)
    allowable = L_in / deflection_limit_ratio

    return (round(delta, 3), round(allowable, 3), delta <= allowable)


@dataclass(frozen=True)
class MaxSpacingResult:
    """Capacity-based maximum post spacing breakdown."""

    spacing_bending_ft: float
    spacing_deflection_ft: float
    governing_ft: float
    governed_by: str  # "bending" | "deflection"


def compute_max_spacing_structural(
    post_key: str,
    pressure_psf: float,
    height_ft: float,
    lever_arm_factor: float = 0.5,
    asd_factor: float = ASD_WIND_FACTOR,
    service_factor: float = SERVICE_WIND_FACTOR,
    deflection_limit_ratio: float = 60.0,
) -> MaxSpacingResult | None:
    """Maximum line-post spacing from structural capacity.

    Solves the bending (ASD) and deflection (serviceability) checks
    for the spacing at which utilization reaches 1.0, assuming a line
    post with full tributary width (one bay)::

        bending:    0.6 * p * h * s * (f * L) = Mn / omega
        deflection: 0.6 * p * h * s * L^3 / (8 E I) = L / ratio

    where p is the strength-level design pressure (psf), h the fence
    height (ft), L = 12 h (in), and f the resultant height factor.

    Returns ``None`` when section properties are unavailable.
    """
    post = POST_TYPES[post_key]
    props = post_section_properties(post)
    m_allow = allowable_moment_lb_in(post)
    if props is None or m_allow is None or pressure_psf <= 0 or height_ft <= 0:
        return None
    _s, _z, i_in4 = props

    L_in = height_ft * 12.0  # noqa: N806
    unit_load_per_ft_spacing = pressure_psf * height_ft  # lb per ft of spacing

    # Bending-limited spacing
    s_bend = m_allow / (asd_factor * unit_load_per_ft_spacing * lever_arm_factor * L_in)

    # Deflection-limited spacing
    delta_allow = L_in / deflection_limit_ratio
    s_defl = (
        delta_allow
        * 8.0
        * E_STEEL_PSI
        * i_in4
        / (service_factor * unit_load_per_ft_spacing * L_in**3)
    )

    governing = min(s_bend, s_defl)
    return MaxSpacingResult(
        spacing_bending_ft=round(s_bend, 2),
        spacing_deflection_ft=round(s_defl, 2),
        governing_ft=round(governing, 2),
        governed_by="bending" if s_bend <= s_defl else "deflection",
    )


# ── Table-based spacing lookup ───────────────────────────────────────
TABLE_DIR = Path(__file__).resolve().parent / "data" / "WLC Tables"

# Available wind speed tables (will be populated if tables exist)
_AVAILABLE_WS: list[int] = []

if TABLE_DIR.exists():
    _AVAILABLE_WS = sorted(int(p.stem.replace("mph", "")) for p in TABLE_DIR.glob("*mph.csv"))


@lru_cache(maxsize=32)
def _load_ws_tables(ws_mph: int) -> dict[PostGroup, dict[str, dict[float, float]]]:
    """
    Parse one <ws>mph.csv into:
      { group: { table_label: { height_ft: spacing_ft } } }

    Returns empty dicts if file doesn't exist or can't be parsed.
    """
    path = TABLE_DIR / f"{ws_mph}mph.csv"
    tables: dict[PostGroup, dict[str, dict[float, float]]] = {
        "IA_REG": {},
        "IA_HIGH": {},
        "IC_PIPE": {},
        "II_CSHAPE": {},
    }

    if not path.exists():
        return tables

    try:
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows = list(reader)

        if len(rows) < 2:
            return tables

        # Parse header: Group, Post Label, height1, height2, ...
        header = rows[0]
        height_cols: list[float] = []
        for col_val in header[2:]:
            try:
                height_cols.append(float(col_val.strip()))
            except (ValueError, TypeError):
                height_cols.append(0.0)

        # Parse data rows
        for row in rows[1:]:
            if len(row) < 3:
                continue
            group_str = row[0].strip()
            label_str = row[1].strip()

            # Match group
            group: PostGroup | None = None
            for g in ("IA_REG", "IA_HIGH", "IC_PIPE", "II_CSHAPE"):
                if group_str.upper() == g:
                    group = g  # type: ignore[assignment]
                    break
            if group is None:
                continue

            spacing_map: dict[float, float] = {}
            for i, col_val in enumerate(row[2:]):
                if i >= len(height_cols):
                    break
                h = height_cols[i]
                val = col_val.strip()
                if val and val != "-":
                    try:
                        spacing_map[h] = float(val)
                    except ValueError:
                        continue

            if spacing_map:
                if label_str not in tables[group]:
                    tables[group][label_str] = {}
                tables[group][label_str].update(spacing_map)

    except Exception:
        # If parsing fails, return empty tables (structural fallback)
        pass

    return tables


def compute_max_spacing_from_tables(
    post_key: str,
    wind_speed_mph: float,
    height_ft: float,
) -> float | None:
    """
    Look up max spacing from CSV tables if available.
    Returns None if tables don't exist or post isn't found.
    """
    post = POST_TYPES[post_key]
    if not post.table_label:
        return None  # nothing to look up

    # Choose conservative wind speed table
    if not _AVAILABLE_WS:
        return None  # no tables available

    ws_candidates = [ws for ws in _AVAILABLE_WS if ws >= wind_speed_mph]
    ws_use = _AVAILABLE_WS[-1] if not ws_candidates else ws_candidates[0]

    all_tables = _load_ws_tables(ws_use)
    group_tables = all_tables.get(post.group, {})
    row = group_tables.get(post.table_label)
    if not row:
        return None

    # Choose height column: smallest tabulated height >= requested height
    heights = sorted(h for h in row if h is not None)
    if not heights:
        return None

    chosen_h = None
    for h in heights:
        if h >= height_ft:
            chosen_h = h
            break
    if chosen_h is None:
        chosen_h = heights[-1]  # if fence taller than table, use most conservative

    spacing = row[chosen_h]
    return spacing


def get_pipe_post_keys() -> list[str]:
    """Return catalog keys for pipe posts only (IC_PIPE group), ordered by size."""
    return [k for k, p in POST_TYPES.items() if p.group == "IC_PIPE"]


__all__ = [
    "CF1_TABLE",
    "C_SHAPE_EFFECTIVE_FACTOR",
    "DEFAULT_CF3",
    "EXPOSURE_CF2",
    "E_STEEL_PSI",
    "OMEGA_BENDING",
    "POST_TYPES",
    "MaxSpacingResult",
    "PostGroup",
    "PostType",
    "allowable_moment_lb_in",
    "bending_capacity_lb_in",
    "channel_section_properties_approx",
    "compute_deflection_check",
    "compute_max_spacing_cf",
    "compute_max_spacing_from_tables",
    "compute_max_spacing_structural",
    "compute_moment_check",
    "get_cf1",
    "get_pipe_post_keys",
    "moment_of_inertia_pipe",
    "nominal_moment_pipe_lb_in",
    "plastic_section_modulus_pipe",
    "post_section_properties",
    "section_modulus_pipe",
]
