"""Lateral soil resistance / footing check per IBC 1807.3.

Implements the IBC 1807.3.2.1 *nonconstrained* embedded post formula
(and the 1807.3.2.2 constrained variant) for round concrete pier
footings supporting fence posts subject to lateral wind loads.

Accuracy notes
--------------
* The allowable lateral soil-bearing pressure ``S1`` is evaluated at
  one-third the embedment depth (IBC 1807.3.2.1), which makes the
  embedment equation implicit; it is solved iteratively here.
* IBC 1806.3.4 permits doubling the tabular lateral bearing values
  for isolated poles (flagpoles, signs, fence posts) that can tolerate
  1/2 in. of motion at grade.  This is standard fence-industry
  practice and enabled by default (``isolated_pole_factor = 2.0``).
* Wind loads from the ASCE 7-22 maps are strength level; the footing
  check is an allowable-stress check, so the 0.6W combination factor
  is applied to the input load.
* The tabulated allowable soil values already include a factor of
  safety, so the check passes when the actual embedment meets the
  required embedment (utilization <= 1.0).

References
----------
- IBC 2021/2024 Section 1807.3 (Embedded posts and poles)
- IBC 2021/2024 Table 1806.2 (Presumptive lateral bearing)
- IBC 2021/2024 Section 1806.3.4 (Isolated poles - 2x increase)
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from windcalc.asce7 import ASD_WIND_FACTOR

# ── Soil Classes per IBC Table 1806.2 ───────────────────────────────
# Lateral bearing pressure in psf per foot of depth below grade.
SOIL_CLASSES: dict[str, tuple[str, float]] = {
    "rock_crystalline": ("Crystalline bedrock (Class 1)", 1200.0),
    "rock_sedimentary": ("Sedimentary rock (Class 2)", 400.0),
    "gravel": ("Sandy gravel, GW/GP (Class 3)", 200.0),
    "sand": ("Sand, silty sand, SW/SP/SM (Class 4)", 150.0),
    "clay": ("Clay, sandy clay, CL/ML (Class 5)", 100.0),
    "default": ("Default - stiff soil (conservative)", 150.0),
}

# IBC 1806.3.4: isolated poles (fence posts qualify) may use 2x the
# tabular lateral-bearing values when 1/2 in. motion at grade under
# short-term lateral loads is acceptable.
ISOLATED_POLE_FACTOR = 2.0

_MIN_EMBED_FT = 1.0  # practical lower bound for the iteration


@dataclass(frozen=True)
class FootingCheckResult:
    """Result of the footing lateral resistance check."""

    overturning_moment_ft_lb: float
    resisting_moment_ft_lb: float
    safety_factor: float
    footing_ok: bool
    min_embedment_ft: float
    actual_embedment_ft: float
    footing_diameter_in: float
    soil_class: str
    soil_label: str
    lateral_bearing_psf_per_ft: float
    concrete_volume_cf: float
    utilization: float = 0.0
    constrained: bool = False
    isolated_pole_factor: float = ISOLATED_POLE_FACTOR
    asd_load_lb: float = 0.0


def _required_embedment_nonconstrained_ft(
    p_lb: float,
    h_ft: float,
    b_ft: float,
    s_psf_per_ft: float,
) -> float:
    """Solve IBC Eq. 18-1 for the required embedment depth (ft).

    ``d = 0.5 A (1 + sqrt(1 + 4.36 h / A))`` with
    ``A = 2.34 P / (S1 b)`` and ``S1`` = allowable lateral soil
    pressure at depth d/3 = ``s_psf_per_ft * (d / 3)``.

    Because S1 depends on d, iterate to convergence.
    """
    d = 3.0  # ft, starting guess
    for _ in range(100):
        s1 = s_psf_per_ft * max(d, _MIN_EMBED_FT) / 3.0
        a = 2.34 * p_lb / (s1 * b_ft)
        d_new = 0.5 * a * (1.0 + math.sqrt(1.0 + 4.36 * h_ft / a))
        if abs(d_new - d) < 1e-4:
            d = d_new
            break
        d = d_new
    return max(d, _MIN_EMBED_FT)


def _required_embedment_constrained_ft(
    p_lb: float,
    h_ft: float,
    b_ft: float,
    s_psf_per_ft: float,
) -> float:
    """Solve IBC Eq. 18-2 (constrained at grade) for embedment (ft).

    ``d^2 = 4.25 P h / (S3 b)`` where ``S3`` is the allowable lateral
    soil pressure at the full embedment depth.
    """
    d = 3.0
    for _ in range(100):
        s3 = s_psf_per_ft * max(d, _MIN_EMBED_FT)
        d_new = math.sqrt(4.25 * p_lb * h_ft / (s3 * b_ft))
        if abs(d_new - d) < 1e-4:
            d = d_new
            break
        d = d_new
    return max(d, _MIN_EMBED_FT)


def _allowable_lateral_load_lb(
    d_ft: float,
    h_ft: float,
    b_ft: float,
    s_psf_per_ft: float,
    constrained: bool,
) -> float:
    """Invert the IBC embedment equations for the allowable load at depth d."""
    if d_ft <= 0:
        return 0.0
    if constrained:
        s3 = s_psf_per_ft * d_ft
        return d_ft**2 * s3 * b_ft / (4.25 * h_ft) if h_ft > 0 else 0.0
    s1 = s_psf_per_ft * d_ft / 3.0
    # d = 0.5A(1 + sqrt(1 + 4.36 h / A))  =>  A = 4 d^2 / (4 d + 4.36 h)
    a = 4.0 * d_ft**2 / (4.0 * d_ft + 4.36 * h_ft)
    return a * s1 * b_ft / 2.34


def compute_footing_check(
    load_per_post_lb: float,
    height_above_grade_ft: float,
    footing_diameter_in: float,
    embedment_depth_in: float,
    soil_class: str = "default",
    required_sf: float = 1.0,
    asd_factor: float = ASD_WIND_FACTOR,
    isolated_pole_factor: float = ISOLATED_POLE_FACTOR,
    constrained: bool = False,
    lever_arm_factor: float = 0.5,
) -> FootingCheckResult:
    """Check footing lateral resistance per IBC 1807.3.2.

    Parameters
    ----------
    load_per_post_lb : float
        Strength-level tributary wind load on one post (lb).  The
        0.6W ASD factor is applied internally via *asd_factor*.
    height_above_grade_ft : float
        Fence height above grade (ft).  The lateral load resultant is
        applied at ``lever_arm_factor x height``.
    footing_diameter_in : float
        Footing diameter in inches.
    embedment_depth_in : float
        Embedment depth below grade in inches.
    soil_class : str
        Soil class key from :data:`SOIL_CLASSES`.
    required_sf : float
        Additional safety factor on top of the IBC allowable values
        (default 1.0 - the presumptive allowables already include FS).
    asd_factor : float
        ASD wind load factor (default 0.6).
    isolated_pole_factor : float
        Lateral-bearing increase per IBC 1806.3.4 (default 2.0;
        set to 1.0 where 1/2 in. motion at grade is unacceptable).
    constrained : bool
        True when the post is restrained at grade (e.g. embedded in a
        slab) - uses IBC Eq. 18-2 instead of Eq. 18-1.
    lever_arm_factor : float
        Resultant height as a fraction of fence height (0.5 uniform;
        0.55 for solid fences).

    Returns
    -------
    FootingCheckResult
    """
    soil_label, s_tab = SOIL_CLASSES.get(soil_class, SOIL_CLASSES["default"])
    s_eff = s_tab * isolated_pole_factor

    d_ft = embedment_depth_in / 12.0
    b_ft = footing_diameter_in / 12.0
    p_asd = max(load_per_post_lb, 0.0) * asd_factor
    h_ft = height_above_grade_ft * lever_arm_factor

    if s_eff > 0 and b_ft > 0 and p_asd > 0:
        if constrained:
            d_req = _required_embedment_constrained_ft(p_asd, h_ft, b_ft, s_eff)
        else:
            d_req = _required_embedment_nonconstrained_ft(p_asd, h_ft, b_ft, s_eff)
        d_req *= math.sqrt(required_sf) if required_sf != 1.0 else 1.0
        p_allow = _allowable_lateral_load_lb(d_ft, h_ft, b_ft, s_eff, constrained)
        sf = p_allow / p_asd if p_asd > 0 else 999.0
        utilization = d_req / d_ft if d_ft > 0 else 999.0
    else:
        d_req = d_ft
        p_allow = 0.0
        sf = 999.0
        utilization = 0.0

    footing_ok = d_ft + 1e-9 >= d_req

    # Overturning / resisting moments at grade (ASD level, reported)
    m_ot = p_asd * h_ft
    m_resist = p_allow * h_ft

    # Concrete volume (cylindrical pier)
    radius_ft = b_ft / 2.0
    concrete_cf = math.pi * radius_ft**2 * d_ft

    return FootingCheckResult(
        overturning_moment_ft_lb=round(m_ot, 1),
        resisting_moment_ft_lb=round(m_resist, 1),
        safety_factor=round(min(sf, 99.0), 2),
        footing_ok=footing_ok,
        min_embedment_ft=round(d_req, 2),
        actual_embedment_ft=round(d_ft, 2),
        footing_diameter_in=footing_diameter_in,
        soil_class=soil_class,
        soil_label=soil_label,
        lateral_bearing_psf_per_ft=s_tab,
        concrete_volume_cf=round(concrete_cf, 3),
        utilization=round(utilization, 3),
        constrained=constrained,
        isolated_pole_factor=isolated_pole_factor,
        asd_load_lb=round(p_asd, 1),
    )


__all__ = [
    "ISOLATED_POLE_FACTOR",
    "SOIL_CLASSES",
    "FootingCheckResult",
    "compute_footing_check",
]
