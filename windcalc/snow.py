"""ASCE 7-22 Chapter 7 snow load calculations.

Implements the full balanced-load chain (ground -> flat roof ->
sloped roof), minimum low-slope loads, rain-on-snow surcharge, snow
density, the revised ASCE 7-22 drift model with the winter wind
parameter W2, and a fence-specific ground drift assessment.

ASCE 7-22 specifics implemented here
------------------------------------
* Ground snow loads ``pg`` are the new strength-level, reliability-
  targeted values (per risk category).  The snow importance factor
  was eliminated in 7-22; ASD checks apply the 0.7S combination
  factor instead.
* Flat roof snow load: ``pf = 0.7 Ce Ct pg`` (Eq. 7.3-1, no Is).
* Minimum low-slope load ``pm`` per Section 7.3.3 / Table 7.3-4
  (pm,max = 25/30/35/40 psf for RC I-IV).
* Slope factor Cs per the revised Figure 7.4-1 (thermal tiers).
* Snow density: ``gamma = 0.13 pg + 14 <= 30 pcf`` (Eq. 7.7-1).
* Drift height with the new winter wind parameter (Section 7.6/7.7)::

      hd = 1.5 * sqrt( pg^0.74 * lu^0.70 * W2^1.7 / gamma )

* Windward drifts use 0.75 hd and a 6 hd width (7-22 change).
* Rain-on-snow surcharge: 8 psf where 0 < pg <= pm,max and the roof
  slope is less than W/50 (Section 7.10, revised in 7-22).

Fence drift assessment
----------------------
Fences act as snow fences: wind-transported ground snow drops into
the sheltered zone at the fence, forming a windward-style drift.  The
assessment estimates the drift geometry using the ASCE windward drift
model with the ground fetch, then evaluates the lateral load the
banked snow applies to the fence with an equivalent-fluid (Rankine
active) model.  This is an advisory serviceability/strength aid -
fences are not roofs and ASCE 7 does not prescribe this check - but
it captures the governing winter condition for solid fences in snow
country and is documented in the output assumptions.

References
----------
- ASCE/SEI 7-22 Chapter 7
- O'Rourke, "Snow Loads: Guide to the Snow Load Provisions of
  ASCE 7-22"
- Tabler, "Controlling Blowing and Drifting Snow with Snow Fences and
  Road Design" (snow fence drift geometry)
"""

from __future__ import annotations

import math

from windcalc.post_catalog import POST_TYPES, allowable_moment_lb_in
from windcalc.schemas import (
    FenceSnowDriftResult,
    RoofSnowResult,
    RoofStepDriftResult,
    SnowEstimateInput,
    SnowEstimateOutput,
)

ASCE7_SNOW_EDITION = "ASCE 7-22"

# ── ASD load combination factor for snow (ASCE 7-22 Section 2.4) ────
# 7-22 ground snow loads are strength level; ASD combos use 0.7S.
ASD_SNOW_FACTOR = 0.7

# ── Minimum snow load upper limits, Table 7.3-4 ──────────────────────
PM_MAX_PSF: dict[str, float] = {
    "I": 25.0,
    "II": 30.0,
    "III": 35.0,
    "IV": 40.0,
}

# Minimum load applies to roof slopes below this (Section 7.3.3).
PM_SLOPE_LIMIT_DEG = 15.0

# ── Exposure factor Ce, Table 7.3-1 ──────────────────────────────────
#   terrain: (fully_exposed, partially_exposed, sheltered)
CE_TABLE: dict[str, dict[str, float]] = {
    "B": {"fully_exposed": 0.9, "partially_exposed": 1.0, "sheltered": 1.2},
    "C": {"fully_exposed": 0.9, "partially_exposed": 1.0, "sheltered": 1.1},
    "D": {"fully_exposed": 0.8, "partially_exposed": 0.9, "sheltered": 1.0},
}

# ── Thermal factor Ct, Tables 7.3-2 / 7.3-3 (simplified presets) ────
THERMAL_CONDITIONS: dict[str, tuple[str, float]] = {
    "heated": (
        "Heated structure (roof R-value < 30)",
        1.0,
    ),
    "heated_high_r": (
        "Heated, well-insulated unventilated roof (R >= 30)",
        1.1,
    ),
    "cold_ventilated": (
        "Heated with ventilated cold roof (R >= 25 below vented space)",
        1.1,
    ),
    "unheated_open": (
        "Unheated / open-air structure (canopy, carport, enclosure roof)",
        1.2,
    ),
    "below_freezing": (
        "Structure intentionally kept below freezing / freezer building",
        1.3,
    ),
    "greenhouse_heated": (
        "Continuously heated greenhouse",
        0.85,
    ),
}

# Snow density cap, Eq. 7.7-1
SNOW_DENSITY_MAX_PCF = 30.0

# Rain-on-snow surcharge (Section 7.10, revised to 8 psf in 7-22)
RAIN_ON_SNOW_PSF = 8.0

# Fallback rain-on-snow slope threshold when W is unknown:
# 1/4 in./ft = 1.19 degrees.
_RAIN_ON_SNOW_DEFAULT_SLOPE_DEG = 1.19

# Equivalent-fluid (Rankine active) coefficient for settled drifted
# snow against a vertical fence, phi ~ 30 deg -> Ka = 1/3.
SNOW_LATERAL_KA = 1.0 / 3.0


# ── Elemental functions ──────────────────────────────────────────────


def snow_density_pcf(pg_psf: float) -> float:
    """Snow density gamma per ASCE 7-22 Eq. 7.7-1.

    ``gamma = 0.13 pg + 14 <= 30`` (pcf).
    """
    return min(0.13 * pg_psf + 14.0, SNOW_DENSITY_MAX_PCF)


def exposure_factor_ce(terrain: str, roof_exposure: str) -> float:
    """Exposure factor Ce per ASCE 7-22 Table 7.3-1."""
    terrain_row = CE_TABLE.get(terrain.upper())
    if terrain_row is None:
        raise KeyError(f"Unknown terrain category: {terrain!r}")
    ce = terrain_row.get(roof_exposure)
    if ce is None:
        raise KeyError(f"Unknown roof exposure: {roof_exposure!r}")
    return ce


def thermal_factor_ct(thermal_condition: str) -> tuple[float, str]:
    """Thermal factor Ct per ASCE 7-22 Tables 7.3-2 / 7.3-3.

    Returns ``(ct, label)``; unknown keys fall back to the
    conservative unheated/open-air value (1.2).
    """
    label, ct = THERMAL_CONDITIONS.get(thermal_condition, THERMAL_CONDITIONS["unheated_open"])
    return ct, label


def flat_roof_snow_load_psf(pg_psf: float, ce: float, ct: float) -> float:
    """Flat roof snow load pf per ASCE 7-22 Eq. 7.3-1.

    ``pf = 0.7 * Ce * Ct * pg`` - the snow importance factor was
    eliminated in 7-22 (risk category is built into pg).
    """
    return 0.7 * ce * ct * pg_psf


def minimum_snow_load_psf(
    pg_psf: float,
    risk_category: str,
    slope_deg: float,
) -> float | None:
    """Minimum low-slope roof load pm per ASCE 7-22 Section 7.3.3.

    Applies to monoslope/hip/gable roofs with slope < 15 degrees:
    ``pm = min(pg, pm_max)`` with pm_max from Table 7.3-4.  This is a
    separate uniform load case (not combined with drift or the
    balanced load).  Returns ``None`` when not applicable.
    """
    if slope_deg >= PM_SLOPE_LIMIT_DEG or pg_psf <= 0:
        return None
    pm_max = PM_MAX_PSF.get(risk_category, PM_MAX_PSF["II"])
    return min(pg_psf, pm_max)


def slope_factor_cs(slope_deg: float, ct: float, slippery: bool) -> float:
    """Roof slope factor Cs per ASCE 7-22 Figure 7.4-1.

    Thermal tiers (revised in 7-22):

    - Ct <= 1.1 (warm roofs), all surfaces:
        Cs = 1 below 30 deg, linear to 0 at 70 deg.
    - 1.1 < Ct < 1.2:
        slippery: Cs = 1 below 10 deg, linear to 0 at 70 deg;
        other:    Cs = 1 below 37.5 deg, linear to 0 at 70 deg.
    - Ct >= 1.2 (cold roofs):
        slippery: Cs = 1 below 15 deg, linear to 0 at 70 deg;
        other:    Cs = 1 below 45 deg, linear to 0 at 70 deg.
    """
    if slope_deg >= 70.0:
        return 0.0

    if ct <= 1.1:
        # 7-22 groups all surfaces together for warm roofs (Ct <= 1.1)
        start = 30.0
    elif ct < 1.2:
        start = 10.0 if slippery else 37.5
    else:
        start = 15.0 if slippery else 45.0

    if slope_deg <= start:
        return 1.0
    return max(0.0, 1.0 - (slope_deg - start) / (70.0 - start))


def drift_height_ft(pg_psf: float, lu_ft: float, w2: float) -> float:
    """Leeward drift height hd per ASCE 7-22 Section 7.6/7.7.

    ``hd = 1.5 * sqrt( pg^0.74 * lu^0.70 * W2^1.7 / gamma )``

    The revised relation (with winter wind parameter W2) is positive
    for all inputs, so no lower-bound clamp is needed.
    """
    if pg_psf <= 0 or lu_ft <= 0 or w2 <= 0:
        return 0.0
    gamma = snow_density_pcf(pg_psf)
    return 1.5 * math.sqrt((pg_psf**0.74) * (lu_ft**0.70) * (w2**1.7) / gamma)


def rain_on_snow_surcharge_psf(
    pg_psf: float,
    risk_category: str,
    slope_deg: float,
    eave_to_ridge_ft: float | None,
) -> tuple[float, bool]:
    """Rain-on-snow surcharge per ASCE 7-22 Section 7.10.

    8 psf surcharge on the balanced load where ``0 < pg <= pm,max``
    and the roof slope (degrees) is less than ``W / 50`` with W the
    eave-to-ridge distance in feet.  When W is unknown a 1/4-in.-per-
    foot threshold is used.

    Returns ``(surcharge_psf, applies)``.
    """
    pm_max = PM_MAX_PSF.get(risk_category, PM_MAX_PSF["II"])
    if pg_psf <= 0 or pg_psf > pm_max:
        return (0.0, False)
    threshold_deg = eave_to_ridge_ft / 50.0 if eave_to_ridge_ft else _RAIN_ON_SNOW_DEFAULT_SLOPE_DEG
    if slope_deg < threshold_deg:
        return (RAIN_ON_SNOW_PSF, True)
    return (0.0, False)


# ── Composite calculations ───────────────────────────────────────────


def compute_roof_snow(inp: SnowEstimateInput) -> RoofSnowResult:
    """Balanced roof snow loads (pf, pm, ps, rain-on-snow)."""
    ce = exposure_factor_ce(inp.terrain, inp.roof_exposure)
    ct, thermal_label = thermal_factor_ct(inp.thermal_condition)
    gamma = snow_density_pcf(inp.pg_psf)

    pf = flat_roof_snow_load_psf(inp.pg_psf, ce, ct)
    cs = slope_factor_cs(inp.slope_deg, ct, inp.slippery_surface)
    ps = cs * pf
    pm = minimum_snow_load_psf(inp.pg_psf, inp.risk_category, inp.slope_deg)
    pm_max = PM_MAX_PSF.get(inp.risk_category, PM_MAX_PSF["II"])

    ros_psf, ros_applies = rain_on_snow_surcharge_psf(
        inp.pg_psf, inp.risk_category, inp.slope_deg, inp.eave_to_ridge_ft
    )

    balanced_depth = ps / gamma if gamma > 0 else 0.0
    design_uniform = max(ps + ros_psf, pm or 0.0)

    return RoofSnowResult(
        ce=ce,
        ct=ct,
        cs=round(cs, 3),
        thermal_label=thermal_label,
        gamma_pcf=round(gamma, 2),
        pf_psf=round(pf, 2),
        ps_psf=round(ps, 2),
        pm_psf=round(pm, 2) if pm is not None else None,
        pm_max_psf=pm_max,
        rain_on_snow_psf=ros_psf,
        rain_on_snow_applies=ros_applies,
        balanced_depth_ft=round(balanced_depth, 2),
        design_uniform_psf=round(design_uniform, 2),
        asd_uniform_psf=round(ASD_SNOW_FACTOR * design_uniform, 2),
    )


def compute_roof_step_drift(
    inp: SnowEstimateInput,
    roof: RoofSnowResult,
) -> RoofStepDriftResult | None:
    """Drift on a lower roof at a roof step per ASCE 7-22 Section 7.7.

    Leeward and windward drifts are evaluated independently and the
    larger governs.  The design drift height is capped at the clear
    height hc; the windward drift width (6 hd) uses the uncapped
    height per the 7-22 provisions.
    """
    if not inp.roof_step_height_ft:
        return None

    gamma = snow_density_pcf(inp.pg_psf)
    hb = roof.ps_psf / gamma if gamma > 0 else 0.0
    hc = max(inp.roof_step_height_ft - hb, 0.0)

    if hb > 0 and hc / hb < 0.2:
        return RoofStepDriftResult(
            hb_ft=round(hb, 2),
            hc_ft=round(hc, 2),
            drift_required=False,
        )

    lu_lee = inp.upper_roof_fetch_ft or 0.0
    lu_wind = inp.lower_roof_fetch_ft or 0.0

    hd_lee = drift_height_ft(inp.pg_psf, lu_lee, inp.w2) if lu_lee > 0 else 0.0
    hd_wind = 0.75 * drift_height_ft(inp.pg_psf, lu_wind, inp.w2) if lu_wind > 0 else 0.0

    governing = "leeward" if hd_lee >= hd_wind else "windward"
    hd_gov = max(hd_lee, hd_wind)
    hd_design = min(hd_gov, hc)

    # Drift width
    if governing == "leeward":
        if hd_gov <= hc:
            width = 4.0 * hd_gov
        else:
            width = min(4.0 * hd_gov**2 / hc, 8.0 * hc) if hc > 0 else 0.0
    else:
        width = 6.0 * hd_gov  # windward width uses the uncapped height

    surcharge = gamma * hd_design
    return RoofStepDriftResult(
        hb_ft=round(hb, 2),
        hc_ft=round(hc, 2),
        drift_required=True,
        hd_leeward_ft=round(hd_lee, 2),
        hd_windward_ft=round(hd_wind, 2),
        governing=governing,
        drift_height_ft=round(hd_design, 2),
        drift_width_ft=round(width, 1),
        drift_surcharge_psf=round(surcharge, 2),
        total_at_step_psf=round(roof.ps_psf + surcharge, 2),
    )


def compute_fence_drift(inp: SnowEstimateInput) -> FenceSnowDriftResult | None:
    """Ground snow drift at the fence and the lateral load it applies.

    Model
    -----
    1. Balanced ground snow depth ``hg = pg / gamma``.
    2. Windward-style drift at the fence: ``hd_w = 0.75 * hd(lu)``
       with lu = open upwind fetch; height limited by the exposed
       fence height above the ground snow.
    3. Lateral load from the banked snow as an equivalent fluid
       (Rankine active, Ka = 1/3, phi ~ 30 deg for settled snow)::

           F = 0.5 * Ka * gamma * d^2      (lb per ft of fence)
           M = F * d / 3                   (ft-lb per ft, at grade)

    4. Optional ASD bending check on the selected post using the
       0.7S snow combination factor.
    """
    if not inp.fence_height_ft:
        return None

    h_fence = inp.fence_height_ft
    gamma = snow_density_pcf(inp.pg_psf)
    hg = inp.pg_psf / gamma if gamma > 0 else 0.0

    hd_w = 0.75 * drift_height_ft(inp.pg_psf, inp.fence_upwind_fetch_ft, inp.w2)
    exposed = max(h_fence - hg, 0.0)
    drift_height = min(hd_w, exposed)
    height_limited = hd_w > exposed
    total_depth = min(hg + drift_height, h_fence + 0.0)
    width = 6.0 * hd_w
    buried = total_depth / h_fence if h_fence > 0 else 0.0

    d = total_depth
    force_plf = 0.5 * SNOW_LATERAL_KA * gamma * d**2
    moment_plf = force_plf * d / 3.0

    force_per_post: float | None = None
    moment_per_post: float | None = None
    utilization: float | None = None
    post_label: str | None = None
    status = "GREEN"

    if inp.post_spacing_ft:
        force_per_post = force_plf * inp.post_spacing_ft
        moment_per_post = moment_plf * inp.post_spacing_ft

        if inp.post_key and inp.post_key in POST_TYPES:
            post = POST_TYPES[inp.post_key]
            post_label = post.label
            m_allow_lb_in = allowable_moment_lb_in(post)
            if m_allow_lb_in and m_allow_lb_in > 0:
                m_asd_lb_in = ASD_SNOW_FACTOR * moment_per_post * 12.0
                utilization = round(m_asd_lb_in / m_allow_lb_in, 3)
                if utilization > 1.0:
                    status = "RED"
                elif utilization > 0.85:
                    status = "YELLOW"

    if status == "GREEN" and buried >= 1.0:
        status = "YELLOW"

    return FenceSnowDriftResult(
        gamma_pcf=round(gamma, 2),
        ground_depth_ft=round(hg, 2),
        surcharge_drift_height_ft=round(drift_height, 2),
        total_depth_at_fence_ft=round(total_depth, 2),
        drift_width_ft=round(width, 1),
        buried_ratio=round(buried, 3),
        height_limited=height_limited,
        lateral_force_plf=round(force_plf, 1),
        lateral_moment_ftlb_per_ft=round(moment_plf, 1),
        post_spacing_ft=inp.post_spacing_ft,
        lateral_force_per_post_lb=(
            round(force_per_post, 1) if force_per_post is not None else None
        ),
        lateral_moment_per_post_ftlb=(
            round(moment_per_post, 1) if moment_per_post is not None else None
        ),
        post_key=inp.post_key if post_label else None,
        post_label=post_label,
        moment_utilization=utilization,
        status=status,  # type: ignore[arg-type]
    )


def _build_assumptions(inp: SnowEstimateInput, out: SnowEstimateOutput) -> list[str]:
    a: list[str] = [
        f"Ground snow load pg = {inp.pg_psf:.0f} psf "
        f"(ASCE 7-22 strength-level value for Risk Category "
        f"{inp.risk_category}); verify at ascehazardtool.org.",
        f"Winter wind parameter W2 = {inp.w2:.2f} (ASCE 7-22 Figure 7.6-1).",
        f"Snow density gamma = 0.13 pg + 14 <= 30 pcf = {out.gamma_pcf:.1f} pcf (Eq. 7.7-1).",
        "ASCE 7-22 snow loads are strength level; ASD load combinations apply 0.7S.",
    ]
    if out.roof is not None:
        r = out.roof
        a.extend(
            [
                f"Flat roof snow load pf = 0.7 x Ce x Ct x pg = "
                f"0.7 x {r.ce} x {r.ct} x {inp.pg_psf:.0f} = {r.pf_psf:.1f} psf "
                "(Eq. 7.3-1; importance factor eliminated in ASCE 7-22).",
                f"Exposure factor Ce = {r.ce} (terrain {inp.terrain}, "
                f"{inp.roof_exposure.replace('_', ' ')}, Table 7.3-1).",
                f"Thermal factor Ct = {r.ct} ({r.thermal_label}, Tables 7.3-2/7.3-3).",
                f"Slope factor Cs = {r.cs} at {inp.slope_deg:.1f} deg "
                f"({'slippery' if inp.slippery_surface else 'non-slippery'} "
                "surface, Figure 7.4-1).",
            ]
        )
        if r.pm_psf is not None:
            a.append(
                f"Minimum low-slope load pm = {r.pm_psf:.1f} psf "
                f"(pg <= pm,max = {r.pm_max_psf:.0f} psf, Table 7.3-4); "
                "separate uniform load case."
            )
        if r.rain_on_snow_applies:
            a.append("Rain-on-snow surcharge 8 psf added to the balanced load (Section 7.10).")
    if out.roof_step_drift is not None and out.roof_step_drift.drift_required:
        a.append(
            "Drift height hd = 1.5 x sqrt(pg^0.74 x lu^0.70 x W2^1.7 / gamma) "
            "(Section 7.6); windward drifts use 0.75 hd and a 6 hd width "
            "(Section 7.7.1); design height capped at the clear height hc."
        )
    if out.fence_drift is not None:
        a.extend(
            [
                "Fence drift: windward drift model (0.75 hd) with the open "
                "ground fetch; drift height limited by the exposed fence "
                "height. The fence is treated as a snow capture fence.",
                "Lateral snow pressure on the fence: equivalent-fluid "
                "(Rankine active) model with Ka = 1/3 (phi ~ 30 deg settled "
                "snow) and gamma from Eq. 7.7-1. Advisory check - not an "
                "ASCE 7 prescribed load; verify with a licensed engineer "
                "for critical installations.",
            ]
        )
    a.append(
        "Snow loads need not be combined with full design wind "
        "(see ASCE 7-22 Chapter 2 load combinations)."
    )
    return a


def _build_warnings(inp: SnowEstimateInput, out: SnowEstimateOutput) -> list[str]:
    w: list[str] = []
    if inp.pg_psf > 100:
        w.append(
            "Ground snow load exceeds 100 psf - mountain/special region; "
            "confirm a site-specific (case study) value."
        )
    if out.roof is not None and out.roof.design_uniform_psf > 60:
        w.append(
            "Roof snow load is very high; structure should be designed by a licensed engineer."
        )
    drift = out.roof_step_drift
    if drift is not None and drift.drift_required and drift.drift_surcharge_psf > 40:
        w.append(
            "Drift surcharge at the roof step exceeds 40 psf; verify the "
            "lower roof framing with the project engineer."
        )
    fd = out.fence_drift
    if fd is not None:
        if fd.buried_ratio >= 1.0:
            w.append(
                "Drifted snow reaches the top of the fence - fabric and "
                "framework will carry the full snow bank."
            )
        elif fd.buried_ratio > 0.6:
            w.append(
                f"Drifted snow buries about {fd.buried_ratio * 100:.0f}% of the "
                "fence height; expect fabric loading and spring-melt "
                "ground movement at posts."
            )
        if fd.moment_utilization is not None and fd.moment_utilization > 1.0:
            w.append(
                "Lateral snow-bank moment exceeds the selected post's "
                "allowable bending - increase post size, reduce spacing, "
                "or plan drift control (snow fence rows upwind)."
            )
    return w


def calculate_snow(inp: SnowEstimateInput) -> SnowEstimateOutput:
    """Run the full ASCE 7-22 snow load estimate."""
    gamma = snow_density_pcf(inp.pg_psf)

    roof = compute_roof_snow(inp) if inp.include_roof else None
    roof_step = None
    if inp.include_roof_step_drift:
        roof_for_drift = roof or compute_roof_snow(inp)
        roof_step = compute_roof_step_drift(inp, roof_for_drift)
    fence_drift = compute_fence_drift(inp) if inp.include_fence_drift else None

    out = SnowEstimateOutput(
        pg_psf=inp.pg_psf,
        risk_category=inp.risk_category,
        w2=inp.w2,
        gamma_pcf=round(gamma, 2),
        roof=roof,
        roof_step_drift=roof_step,
        fence_drift=fence_drift,
    )

    status = "GREEN"
    if fence_drift is not None:
        status = fence_drift.status
    out.overall_status = status  # type: ignore[assignment]

    out.assumptions = _build_assumptions(inp, out)
    out.warnings = _build_warnings(inp, out)
    return out


__all__ = [
    "ASCE7_SNOW_EDITION",
    "ASD_SNOW_FACTOR",
    "CE_TABLE",
    "PM_MAX_PSF",
    "PM_SLOPE_LIMIT_DEG",
    "RAIN_ON_SNOW_PSF",
    "SNOW_DENSITY_MAX_PCF",
    "SNOW_LATERAL_KA",
    "THERMAL_CONDITIONS",
    "calculate_snow",
    "compute_fence_drift",
    "compute_roof_snow",
    "compute_roof_step_drift",
    "drift_height_ft",
    "exposure_factor_ce",
    "flat_roof_snow_load_psf",
    "minimum_snow_load_psf",
    "rain_on_snow_surcharge_psf",
    "slope_factor_cs",
    "snow_density_pcf",
    "thermal_factor_ct",
]
