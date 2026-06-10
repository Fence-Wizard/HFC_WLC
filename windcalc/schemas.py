"""Pydantic schemas for windcalc data models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, computed_field, field_validator


# Legacy schemas retained for backward compatibility with the JSON API.
class FenceSpecs(BaseModel):
    """Fence specifications for wind load calculation."""

    height: float = Field(..., description="Fence height in feet", gt=0)
    width: float = Field(..., description="Fence width/length in feet", gt=0)
    material: str = Field(..., description="Fence material type")
    location: str = Field(..., description="Installation location")


class WindConditions(BaseModel):
    """Wind conditions for calculation."""

    wind_speed: float = Field(..., description="Design wind speed in mph", gt=0)
    exposure_category: str = Field(default="B", description="Exposure category (A, B, C, D)")
    importance_factor: float = Field(default=1.0, description="Importance factor", gt=0)


class WindLoadRequest(BaseModel):
    """Request model for wind load calculation."""

    fence: FenceSpecs
    wind: WindConditions
    project_name: str | None = Field(None, description="Optional project identifier")


class WindLoadResult(BaseModel):
    """Result model for wind load calculation."""

    project_name: str | None = None
    design_pressure: float = Field(..., description="Design wind pressure in psf")
    total_load: float = Field(..., description="Total wind load in lbs")
    fence_specs: FenceSpecs
    wind_conditions: WindConditions
    calculation_notes: str | None = None


# Wizard-friendly schemas
class Recommendation(BaseModel):
    """Recommended post and footing selection."""

    post_key: str | None = Field(None, description="Catalog key for the recommended post")
    post_label: str | None = Field(None, description="Human-friendly label sourced from POST_TYPES")
    # Kept for backward compatibility with legacy UI strings; prefer post_key/post_label.
    post_size: str | None = Field(
        None, description="Deprecated: legacy post size label (use post_key instead)"
    )
    od_in: float | None = Field(None, description="Post outer diameter in inches")
    wall_in: float | None = Field(None, description="Post wall thickness in inches")
    fy_ksi: float | None = Field(None, description="Post yield strength in ksi")
    footing_diameter_in: float | None = Field(None, description="Footing diameter in inches")
    embedment_in: float | None = Field(None, description="Embedment depth in inches")


class EstimateInput(BaseModel):
    """Inputs for a bay-style wind load estimate."""

    wind_speed_mph: float = Field(
        ..., gt=0, le=300, description="Design wind speed in mph (ASCE 7 range)"
    )
    height_total_ft: float = Field(..., gt=0, le=50, description="Total fence height in feet")
    post_spacing_ft: float = Field(..., gt=0, le=30, description="Spacing between posts in feet")
    fence_length_ft: float | None = Field(
        None,
        gt=0,
        description=(
            "Total fence run length in feet (optional). "
            "Used to compute B/s aspect ratio for Cf lookup. "
            "If omitted, B/s >= 20 (long run) is assumed."
        ),
    )
    exposure: Literal["B", "C", "D"] = Field(
        default="C", description="Exposure category (B, C, or D)"
    )
    fence_type: str = Field(
        default="chain_link_open",
        description="Fence type key (determines solidity ratio and Cf)",
    )
    risk_category: Literal["I", "II", "III", "IV"] = Field(
        default="III",
        description="Risk category (I-IV) per ASCE 7-22 Table 1.5-1",
    )
    soil_type: str | None = Field(
        None, description="Soil class key for footing check (e.g. 'sand', 'clay')"
    )
    # Topographic factor Kzt (ASCE 7-22 Section 26.8)
    kzt: float = Field(
        default=1.0,
        ge=1.0,
        le=3.0,
        description="Topographic factor Kzt (1.0 for flat terrain, >1.0 for hills/ridges)",
    )
    # Ground elevation factor Ke (ASCE 7-22 Table 26.9-1)
    ground_elevation_ft: float | None = Field(
        None,
        ge=-1000,
        le=15000,
        description=(
            "Site ground elevation above sea level in feet (optional). "
            "Used for the ASCE 7-22 ground elevation factor Ke; "
            "omit to use Ke = 1.0 (conservative)."
        ),
    )
    # Embedment overrides
    embedment_depth_in: float | None = Field(
        None, gt=0, le=120, description="User override for embedment depth (inches)"
    )
    footing_diameter_in: float | None = Field(
        None, gt=0, le=60, description="User override for footing diameter (inches)"
    )
    # Dual post selections
    line_post_key: str | None = Field(
        None, description="Optional line post key override (e.g., '2_3_8_SS40')"
    )
    terminal_post_key: str | None = Field(
        None, description="Optional terminal post key override (e.g., '3_1_2_SS40')"
    )
    # Gate / corner post selections
    gate_post_key: str | None = Field(None, description="Optional gate post key override")
    corner_post_key: str | None = Field(None, description="Optional corner post key override")
    num_gates: int = Field(
        default=0, ge=0, description="Number of gate openings (each needs 2 gate posts)"
    )
    num_corners: int = Field(default=0, ge=0, description="Number of corners")
    # Deprecated single selections (kept for backward compatibility)
    post_role: Literal["line", "terminal"] = Field(
        default="line",
        description="Deprecated: single post role; prefer line/terminal post keys",
    )
    post_key: str | None = Field(
        None, description="Deprecated: single post key override (prefer line/terminal keys)"
    )
    post_size: str | None = Field(
        None,
        description="Legacy post size override string (e.g., '2-3/8\" SS40'); prefer post_key",
    )

    @field_validator("exposure", mode="before")
    @classmethod
    def _normalize_exposure(cls, v: str) -> str:
        return v.upper() if isinstance(v, str) else v

    @computed_field  # type: ignore[prop-decorator]
    @property
    def area_per_bay_ft2(self) -> float:
        """Calculated tributary area for a single bay."""
        return self.height_total_ft * self.post_spacing_ft

    @computed_field  # type: ignore[prop-decorator]
    @property
    def aspect_ratio_bs(self) -> float | None:
        """B/s aspect ratio (fence length / height), or None if length unknown."""
        if self.fence_length_ft and self.height_total_ft > 0:
            return self.fence_length_ft / self.height_total_ft
        return None


class DesignParameters(BaseModel):
    """ASCE 7-22 intermediate calculation values for traceability."""

    asce7_edition: str = Field(default="ASCE 7-22", description="Code edition")
    kz: float = Field(..., description="Velocity pressure exposure coefficient")
    kzt: float = Field(default=1.0, description="Topographic factor")
    ke: float = Field(default=1.0, description="Ground elevation factor (Table 26.9-1)")
    kd: float = Field(..., description="Wind directionality factor (applied in force eq.)")
    g: float = Field(..., description="Gust-effect factor (rigid)")
    cf_solid: float = Field(
        ..., description="Case A force coefficient for solid wall (Fig. 29.3-1)"
    )
    porosity_reduction: float = Field(
        default=1.0,
        description="Porosity reduction factor 1-(1-eps)^1.5 (Fig. 29.3-1 Note 2)",
    )
    cf: float = Field(..., description="Net force coefficient (Cf_solid x porosity reduction)")
    cf_end: float | None = Field(
        None,
        description=(
            "Net Case C end-zone force coefficient for terminal/corner posts "
            "of mostly-solid fences (None when Case C does not apply)"
        ),
    )
    solidity: float = Field(..., description="Solidity ratio epsilon (0-1)")
    fence_type: str = Field(..., description="Fence type key")
    qz_psf: float = Field(..., description="Velocity pressure in psf (Eq. 26.10-1)")
    lever_arm_factor: float = Field(
        default=0.5,
        description="Wind resultant height as fraction of fence height",
    )
    asd_wind_factor: float = Field(
        default=0.6,
        description="ASD load combination factor applied to strength-level wind",
    )


class FootingResult(BaseModel):
    """Results from the IBC 1807.3 lateral soil resistance check."""

    overturning_moment_ft_lb: float = 0.0
    resisting_moment_ft_lb: float = 0.0
    safety_factor: float = 0.0
    footing_ok: bool = True
    min_embedment_ft: float = 0.0
    actual_embedment_ft: float = 0.0
    footing_diameter_in: float = 0.0
    soil_label: str = ""
    concrete_volume_cf: float = 0.0
    utilization: float = Field(
        default=0.0,
        description="Required embedment / actual embedment (>1.0 = inadequate)",
    )
    asd_load_lb: float = Field(
        default=0.0, description="ASD-level lateral load used for the check (0.6W)"
    )


class DeflectionResult(BaseModel):
    """Results from the post deflection (serviceability) check."""

    deflection_in: float = 0.0
    allowable_in: float = 0.0
    deflection_ok: bool = True
    ratio: float = 0.0


class SharedResult(BaseModel):
    pressure_psf: float = Field(
        ..., description="Strength-level design pressure, interior (Case A) zone"
    )
    end_zone_pressure_psf: float | None = Field(
        None,
        description=(
            "Strength-level Case C end-zone pressure near fence ends/corners "
            "(mostly-solid fences only)"
        ),
    )
    area_per_bay_ft2: float
    total_load_lb: float = Field(..., description="Strength-level load on one bay")
    load_per_post_lb: float = Field(
        ...,
        description=(
            "Strength-level line post load (full tributary bay; legacy alias for line_post_load_lb)"
        ),
    )
    line_post_load_lb: float = Field(
        default=0.0,
        description="Strength-level tributary load on an interior line post (p x h x s)",
    )
    terminal_post_load_lb: float = Field(
        default=0.0,
        description=(
            "Strength-level tributary load on an end/terminal post (end-zone pressure x h x s/2)"
        ),
    )
    design_params: DesignParameters | None = None


class BlockResult(BaseModel):
    post_key: str | None = None
    post_label: str | None = None
    recommended: Recommendation
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    pressure_psf: float | None = Field(
        None, description="Strength-level zone pressure used for this post role"
    )
    tributary_width_ft: float | None = Field(
        None, description="Tributary width used for this post role (ft)"
    )
    post_load_lb: float | None = Field(
        None, description="Strength-level tributary wind force on this post (lb)"
    )
    max_spacing_ft: float | None = None
    max_spacing_source: str | None = Field(
        None, description="Source of the spacing limit (table | bending | deflection)"
    )
    M_demand_ft_lb: float | None = None
    M_allow_ft_lb: float | None = None
    moment_ok: bool | None = None
    spacing_ratio: float | None = Field(
        None, description="Requested spacing / max spacing (>1.0 = over limit)"
    )
    moment_ratio: float | None = Field(
        None, description="M_demand / M_allow (>1.0 = over capacity)"
    )
    footing: FootingResult | None = None
    deflection: DeflectionResult | None = None
    status: Literal["GREEN", "YELLOW", "RED"] = "GREEN"


class QuantitiesResult(BaseModel):
    """Material quantity takeoff for a fence run."""

    fence_length_ft: float = 0.0
    num_line_posts: int = 0
    num_terminal_posts: int = 0
    num_corner_posts: int = 0
    num_gate_posts: int = 0
    total_posts: int = 0
    top_rail_lf: float = 0.0
    fabric_sf: float = 0.0
    total_concrete_cf: float = 0.0
    total_concrete_cy: float = 0.0
    line_post_length_ft: float = 0.0
    terminal_post_length_ft: float = 0.0


class EstimateOutput(BaseModel):
    """Wind load estimate for a single bay."""

    # Combined response
    shared: SharedResult
    line: BlockResult
    terminal: BlockResult
    overall_status: str = "GREEN"
    quantities: QuantitiesResult | None = None
    # Legacy top-level fields (mapped to line block for compatibility)
    pressure_psf: float = Field(..., description="Applied pressure in psf (legacy; line block)")
    area_per_bay_ft2: float = Field(
        ...,
        description="Area of a single bay in square feet (legacy; line block)",
    )
    total_load_lb: float = Field(
        ...,
        description="Total load on a bay in pounds (legacy; line block)",
    )
    load_per_post_lb: float = Field(..., description="Load per post in pounds (legacy; line block)")
    recommended: Recommendation
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    max_spacing_ft: float | None = Field(
        None,
        description="Maximum recommended spacing for the chosen post (legacy; line block)",
    )
    M_demand_ft_lb: float | None = Field(
        None,
        description="Bending moment demand in ft-lb (legacy; line block)",
    )
    M_allow_ft_lb: float | None = Field(
        None,
        description="Allowable bending moment in ft-lb (legacy; line block)",
    )


# ── Fence concrete takeoff schemas ────────────────────────────────────
class ConcreteHoleSpecInput(BaseModel):
    """Single fence hole specification row for concrete estimating."""

    post_type: str = Field(default="", description="User-facing post type label")
    hole_diameter_in: float = Field(..., gt=0, le=60, description="Hole diameter (in)")
    hole_depth_in: float = Field(..., gt=0, le=144, description="Hole depth (in)")
    hole_count: int = Field(..., ge=1, le=100000, description="Number of holes")


class ConcreteEstimateInput(BaseModel):
    """Input model for fence concrete takeoff."""

    hole_specs: list[ConcreteHoleSpecInput] = Field(..., min_length=1)
    include_waste: bool = Field(default=False, description="Include waste factor in totals")
    waste_percent: float = Field(
        default=10.0,
        ge=0.0,
        le=30.0,
        description="Waste allowance percent applied to concrete volume",
    )
    project_name: str = ""
    location: str = ""
    estimator: str = ""


class ConcreteHoleSpecOutput(BaseModel):
    """Calculated output for a single hole specification row."""

    post_type: str = ""
    hole_diameter_in: float = 0.0
    hole_depth_in: float = 0.0
    hole_count: int = 0
    volume_per_hole_cf: float = 0.0
    total_volume_cf: float = 0.0
    total_volume_cy: float = 0.0
    bags_60lb: int = 0


class ConcreteEstimateOutput(BaseModel):
    """Calculated concrete takeoff summary."""

    rows: list[ConcreteHoleSpecOutput] = Field(default_factory=list)
    total_holes: int = 0
    subtotal_volume_cf: float = 0.0
    waste_percent: float = 0.0
    waste_volume_cf: float = 0.0
    total_volume_cf: float = 0.0
    total_volume_cy: float = 0.0
    bags_60lb: int = 0
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ── Snow load schemas (ASCE 7-22 Chapter 7) ──────────────────────────


class SnowEstimateInput(BaseModel):
    """Inputs for an ASCE 7-22 snow load estimate.

    Ground snow loads ``pg`` are the strength-level, risk-targeted
    values from the ASCE 7-22 maps / ASCE Hazard Tool for the project
    risk category.
    """

    pg_psf: float = Field(
        ...,
        ge=0,
        le=500,
        description=(
            "Ground snow load pg in psf (ASCE 7-22 strength-level value "
            "for the project risk category)"
        ),
    )
    risk_category: Literal["I", "II", "III", "IV"] = Field(
        default="II", description="Risk category per ASCE 7-22 Table 1.5-1"
    )
    w2: float = Field(
        default=0.50,
        ge=0.1,
        le=1.0,
        description=(
            "Winter wind parameter W2 (ASCE 7-22 Fig. 7.6-1): fraction of "
            "Oct-Apr hours with wind >= 10 mph. Typical 0.25 (calm West) "
            "to 0.65 (windy Midwest/Northeast)."
        ),
    )
    # ── Roof snow (canopies, enclosure roofs, gate structures) ──────
    include_roof: bool = Field(default=True, description="Compute roof snow loads (pf/pm/ps)")
    terrain: Literal["B", "C", "D"] = Field(
        default="C", description="Terrain category for exposure factor Ce"
    )
    roof_exposure: Literal["fully_exposed", "partially_exposed", "sheltered"] = Field(
        default="partially_exposed", description="Roof exposure for Ce"
    )
    thermal_condition: str = Field(
        default="unheated_open",
        description="Thermal condition key (determines Ct, Table 7.3-2/7.3-3)",
    )
    slope_deg: float = Field(default=0.0, ge=0.0, le=90.0, description="Roof slope in degrees")
    slippery_surface: bool = Field(
        default=False,
        description="Unobstructed slippery roof surface (metal, membrane)",
    )
    eave_to_ridge_ft: float | None = Field(
        None, gt=0, description="Horizontal eave-to-ridge distance W (ft)"
    )
    # ── Roof-step drift (lower roof next to taller structure) ───────
    include_roof_step_drift: bool = Field(
        default=False,
        description="Compute drift on a lower roof at a roof step (Section 7.7)",
    )
    upper_roof_fetch_ft: float | None = Field(
        None, gt=0, description="Upper-roof fetch lu for the leeward drift (ft)"
    )
    lower_roof_fetch_ft: float | None = Field(
        None, gt=0, description="Lower-roof fetch lu for the windward drift (ft)"
    )
    roof_step_height_ft: float | None = Field(
        None, gt=0, description="Roof step height from lower roof surface (ft)"
    )
    # ── Fence / ground drift (snow accumulation at the fence) ───────
    include_fence_drift: bool = Field(
        default=False,
        description=(
            "Assess ground snow drift formed at the fence (fence acts as a "
            "snow fence / capture wall) and the lateral load it applies"
        ),
    )
    fence_height_ft: float | None = Field(
        None, gt=0, le=50, description="Fence height above grade (ft)"
    )
    fence_upwind_fetch_ft: float = Field(
        default=300.0,
        gt=0,
        le=5000,
        description="Open upwind fetch distance feeding the fence drift (ft)",
    )
    post_spacing_ft: float | None = Field(
        None,
        gt=0,
        le=30,
        description="Post spacing for the lateral snow check (optional)",
    )
    post_key: str | None = Field(
        None, description="Post catalog key for the lateral snow check (optional)"
    )
    # Project metadata
    project_name: str = ""
    location: str = ""
    estimator: str = ""

    @field_validator("terrain", mode="before")
    @classmethod
    def _normalize_terrain(cls, v: str) -> str:
        return v.upper() if isinstance(v, str) else v


class RoofSnowResult(BaseModel):
    """Balanced roof snow loads per ASCE 7-22 Sections 7.3-7.4."""

    ce: float = Field(..., description="Exposure factor (Table 7.3-1)")
    ct: float = Field(..., description="Thermal factor (Table 7.3-2/7.3-3)")
    cs: float = Field(..., description="Slope factor (Figure 7.4-1)")
    thermal_label: str = ""
    gamma_pcf: float = Field(..., description="Snow density (Eq. 7.7-1)")
    pf_psf: float = Field(..., description="Flat roof snow load (Eq. 7.3-1)")
    ps_psf: float = Field(..., description="Sloped roof snow load (Eq. 7.4-1)")
    pm_psf: float | None = Field(
        None, description="Minimum low-slope load case (Section 7.3.3), if applicable"
    )
    pm_max_psf: float = Field(0.0, description="pm upper limit for the risk category (Table 7.3-4)")
    rain_on_snow_psf: float = Field(0.0, description="Rain-on-snow surcharge (Section 7.10)")
    rain_on_snow_applies: bool = False
    balanced_depth_ft: float = Field(
        0.0, description="Balanced snow depth on the roof (ps / gamma)"
    )
    design_uniform_psf: float = Field(
        0.0,
        description=(
            "Governing uniform roof load: max(ps + rain-on-snow, pm). "
            "Strength level; multiply by 0.7 for ASD."
        ),
    )
    asd_uniform_psf: float = Field(
        0.0, description="0.7 x design_uniform_psf (ASD load combination level)"
    )


class RoofStepDriftResult(BaseModel):
    """Drift surcharge on a lower roof per ASCE 7-22 Section 7.7."""

    hb_ft: float = Field(0.0, description="Balanced snow depth on lower roof")
    hc_ft: float = Field(0.0, description="Clear height from balanced snow to step")
    drift_required: bool = True
    hd_leeward_ft: float = 0.0
    hd_windward_ft: float = 0.0
    governing: str = Field("leeward", description="Governing drift mechanism")
    drift_height_ft: float = Field(0.0, description="Design drift height (capped at hc)")
    drift_width_ft: float = 0.0
    drift_surcharge_psf: float = Field(
        0.0, description="Peak drift surcharge at the step (gamma x drift height)"
    )
    total_at_step_psf: float = Field(
        0.0, description="Balanced + drift surcharge at the step (strength level)"
    )


class FenceSnowDriftResult(BaseModel):
    """Ground drift at the fence and resulting lateral snow load."""

    gamma_pcf: float = 0.0
    ground_depth_ft: float = Field(0.0, description="Balanced ground snow depth (pg / gamma)")
    surcharge_drift_height_ft: float = Field(
        0.0, description="Windward drift height at the fence above ground snow"
    )
    total_depth_at_fence_ft: float = Field(
        0.0, description="Total snow depth against the fence (ground + drift)"
    )
    drift_width_ft: float = Field(0.0, description="Horizontal extent of the drift (6 x hd)")
    buried_ratio: float = Field(
        0.0, description="Total snow depth / fence height (1.0 = fabric fully buried)"
    )
    height_limited: bool = Field(
        False, description="True when the drift is limited by the fence height"
    )
    lateral_force_plf: float = Field(
        0.0, description="Lateral snow force per foot of fence (strength level)"
    )
    lateral_moment_ftlb_per_ft: float = Field(
        0.0, description="Grade-level moment per foot of fence (strength level)"
    )
    post_spacing_ft: float | None = None
    lateral_force_per_post_lb: float | None = None
    lateral_moment_per_post_ftlb: float | None = None
    post_key: str | None = None
    post_label: str | None = None
    moment_utilization: float | None = Field(
        None, description="ASD (0.7S) moment utilization on the selected post"
    )
    status: Literal["GREEN", "YELLOW", "RED"] = "GREEN"


class SnowEstimateOutput(BaseModel):
    """Full ASCE 7-22 snow load estimate."""

    pg_psf: float
    risk_category: str
    w2: float
    gamma_pcf: float = 0.0
    roof: RoofSnowResult | None = None
    roof_step_drift: RoofStepDriftResult | None = None
    fence_drift: FenceSnowDriftResult | None = None
    overall_status: Literal["GREEN", "YELLOW", "RED"] = "GREEN"
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


# ── Multi-segment schemas ────────────────────────────────────────────


class SegmentInput(BaseModel):
    """Input for a single fence segment in a multi-segment project."""

    label: str = Field(default="Segment 1", description="Segment label")
    height_total_ft: float = Field(..., gt=0, le=50)
    post_spacing_ft: float = Field(..., gt=0, le=30)
    fence_length_ft: float = Field(..., gt=0, le=50000)
    fence_type: str = Field(default="chain_link_open")
    line_post_key: str | None = None
    terminal_post_key: str | None = None
    gate_post_key: str | None = None
    corner_post_key: str | None = None
    num_terminals: int = Field(default=2, ge=0)
    num_corners: int = Field(default=0, ge=0)
    num_gates: int = Field(default=0, ge=0)


class ProjectInput(BaseModel):
    """Multi-segment project input with shared wind parameters."""

    wind_speed_mph: float = Field(..., gt=0, le=300)
    exposure: Literal["B", "C", "D"] = Field(default="C")
    risk_category: Literal["I", "II", "III", "IV"] = Field(default="III")
    kzt: float = Field(default=1.0, ge=1.0, le=3.0)
    ground_elevation_ft: float | None = Field(default=None, ge=-1000, le=15000)
    soil_type: str | None = None
    embedment_depth_in: float | None = None
    footing_diameter_in: float | None = None
    segments: list[SegmentInput] = Field(..., min_length=1)

    # Project metadata
    project_name: str = ""
    location: str = ""
    estimator: str = ""


class SegmentOutput(BaseModel):
    """Output for a single segment in a multi-segment project."""

    label: str = ""
    estimate: EstimateOutput
    quantities: QuantitiesResult | None = None


class ProjectOutput(BaseModel):
    """Multi-segment project output with combined quantities."""

    segments: list[SegmentOutput] = Field(default_factory=list)
    overall_status: str = "GREEN"
    total_quantities: QuantitiesResult | None = None


__all__ = [
    "BlockResult",
    "ConcreteEstimateInput",
    "ConcreteEstimateOutput",
    "ConcreteHoleSpecInput",
    "ConcreteHoleSpecOutput",
    "DeflectionResult",
    "DesignParameters",
    "EstimateInput",
    "EstimateOutput",
    "FenceSnowDriftResult",
    "FenceSpecs",
    "FootingResult",
    "ProjectInput",
    "ProjectOutput",
    "QuantitiesResult",
    "Recommendation",
    "RoofSnowResult",
    "RoofStepDriftResult",
    "SegmentInput",
    "SegmentOutput",
    "SharedResult",
    "SnowEstimateInput",
    "SnowEstimateOutput",
    "WindConditions",
    "WindLoadRequest",
    "WindLoadResult",
]
