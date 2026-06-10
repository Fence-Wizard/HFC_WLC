"""FastAPI REST API router for windcalc."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from windcalc.concrete import calculate_concrete_estimate
from windcalc.engine import calculate, calculate_project, calculate_wind_load
from windcalc.schemas import (
    ConcreteEstimateInput,
    ConcreteEstimateOutput,
    EstimateInput,
    EstimateOutput,
    ProjectInput,
    ProjectOutput,
    SnowEstimateInput,
    SnowEstimateOutput,
    WindLoadRequest,
    WindLoadResult,
)
from windcalc.snow import calculate_snow

logger = logging.getLogger(__name__)

# ── Legacy API (backward compatible) ─────────────────────────────────
router = APIRouter(prefix="/api", tags=["api"])


@router.get("/")
async def api_root() -> dict[str, object]:
    """API root endpoint."""
    return {
        "message": "Windcalc API",
        "version": "0.3.0",
        "endpoints": [
            "/api/calculate",
            "/api/health",
            "/api/v1/estimate",
            "/api/v1/snow-estimate",
            "/api/v1/concrete-estimate",
            "/api/v1/project",
            "/api/v1/wind-speed-lookup",
            "/api/v1/ground-snow-lookup",
        ],
    }


@router.get("/health")
async def api_health() -> dict[str, str]:
    """API health check endpoint."""
    return {"status": "healthy"}


@router.post("/calculate", response_model=WindLoadResult)
async def legacy_calculate(request: WindLoadRequest) -> WindLoadResult:
    """Calculate wind load (legacy endpoint).

    .. deprecated:: 0.2.0
        Use ``POST /api/v1/estimate`` with :class:`EstimateInput` instead.
    """
    try:
        result = calculate_wind_load(request)
        return result
    except ValueError as e:
        logger.warning("Calculation error: %s", e)
        raise HTTPException(status_code=400, detail=f"Calculation error: {e!s}") from e
    except Exception:
        logger.exception("Unexpected error during calculation")
        raise HTTPException(
            status_code=500, detail="An unexpected error occurred during calculation"
        ) from None


# ── Modern API v1 ────────────────────────────────────────────────────
v1_router = APIRouter(prefix="/api/v1", tags=["api-v1"])


@v1_router.post("/estimate", response_model=EstimateOutput)
async def estimate(request: EstimateInput) -> EstimateOutput:
    """Calculate ASCE 7-22 wind load estimate for a fence bay.

    Accepts full :class:`EstimateInput` with dual line/terminal post
    selection, fence type, exposure, and optional fence run length
    for B/s aspect ratio.

    Returns :class:`EstimateOutput` with pressure, loads, bending checks,
    spacing checks, utilization ratios, and status (GREEN/YELLOW/RED).
    """
    try:
        result = calculate(request)
        return result
    except ValueError as e:
        logger.warning("Estimate error: %s", e)
        raise HTTPException(status_code=400, detail=f"Estimate error: {e!s}") from e
    except Exception:
        logger.exception("Unexpected error during estimate")
        raise HTTPException(status_code=500, detail="An unexpected error occurred") from None


@v1_router.post("/concrete-estimate", response_model=ConcreteEstimateOutput)
async def concrete_estimate(request: ConcreteEstimateInput) -> ConcreteEstimateOutput:
    """Calculate fence concrete takeoff for one or more hole-spec rows."""
    try:
        return calculate_concrete_estimate(request)
    except ValueError as e:
        logger.warning("Concrete estimate error: %s", e)
        raise HTTPException(status_code=400, detail=f"Concrete estimate error: {e!s}") from e
    except Exception:
        logger.exception("Unexpected error during concrete estimate")
        raise HTTPException(status_code=500, detail="An unexpected error occurred") from None


@v1_router.post("/snow-estimate", response_model=SnowEstimateOutput)
async def snow_estimate(request: SnowEstimateInput) -> SnowEstimateOutput:
    """Calculate ASCE 7-22 snow loads.

    Covers balanced roof snow (pf/pm/ps with Ce, Ct, Cs), rain-on-snow,
    roof-step drift with the ASCE 7-22 winter wind parameter W2, and
    the fence ground-drift / lateral snow assessment.
    """
    try:
        return calculate_snow(request)
    except ValueError as e:
        logger.warning("Snow estimate error: %s", e)
        raise HTTPException(status_code=400, detail=f"Snow estimate error: {e!s}") from e
    except Exception:
        logger.exception("Unexpected error during snow estimate")
        raise HTTPException(status_code=500, detail="An unexpected error occurred") from None


@v1_router.get("/ground-snow-lookup")
async def ground_snow_lookup(zip_code: str, risk_category: str = "II") -> dict[str, object]:
    """Look up approximate ASCE 7-22 ground snow load and W2 from ZIP code."""
    from windcalc.ground_snow_lookup import lookup_ground_snow

    pg, w2, region, note = lookup_ground_snow(zip_code, risk_category)
    return {
        "zip_code": zip_code,
        "risk_category": risk_category,
        "pg_psf": pg,
        "w2": w2,
        "region": region,
        "note": note,
    }


@v1_router.get("/snow-parameters")
async def list_snow_parameters() -> dict[str, object]:
    """List thermal conditions and terrain/exposure options for snow inputs."""
    from windcalc.snow import CE_TABLE, PM_MAX_PSF, THERMAL_CONDITIONS

    return {
        "thermal_conditions": [
            {"key": k, "label": label, "ct": ct} for k, (label, ct) in THERMAL_CONDITIONS.items()
        ],
        "terrain_categories": sorted(CE_TABLE.keys()),
        "roof_exposures": ["fully_exposed", "partially_exposed", "sheltered"],
        "pm_max_psf": PM_MAX_PSF,
    }


@v1_router.get("/fence-types")
async def list_fence_types() -> dict[str, object]:
    """List available fence types with solidity ratios."""
    from windcalc.asce7 import FENCE_TYPES

    return {
        "fence_types": [
            {
                "key": ft.key,
                "label": ft.label,
                "solidity": ft.solidity,
                "description": ft.description,
            }
            for ft in FENCE_TYPES.values()
        ]
    }


@v1_router.get("/post-types")
async def list_post_types() -> dict[str, object]:
    """List available post types with section properties."""
    from windcalc.post_catalog import POST_TYPES

    return {
        "post_types": [
            {
                "key": p.key,
                "label": p.label,
                "group": p.group,
                "od_in": p.od_in,
                "wall_in": p.wall_in,
                "fy_ksi": p.fy_ksi,
            }
            for p in POST_TYPES.values()
            if p.group == "IC_PIPE"
        ]
    }


@v1_router.post("/project", response_model=ProjectOutput)
async def project_estimate(request: ProjectInput) -> ProjectOutput:
    """Multi-segment fence project analysis.

    Accepts a project with shared wind parameters and multiple fence
    segments. Returns per-segment results, combined quantities, and
    overall status.
    """
    try:
        return calculate_project(request)
    except ValueError as e:
        logger.warning("Project estimate error: %s", e)
        raise HTTPException(status_code=400, detail=f"Project error: {e!s}") from e
    except Exception:
        logger.exception("Unexpected error during project estimate")
        raise HTTPException(status_code=500, detail="An unexpected error occurred") from None


@v1_router.get("/wind-speed-lookup")
async def wind_speed_lookup(zip_code: str, risk_category: str = "II") -> dict[str, object]:
    """Look up approximate ASCE 7-22 wind speed from ZIP code."""
    from windcalc.wind_speed_lookup import lookup_wind_speed

    speed, region = lookup_wind_speed(zip_code, risk_category)
    return {
        "zip_code": zip_code,
        "risk_category": risk_category,
        "wind_speed_mph": speed,
        "region": region,
    }


@v1_router.get("/soil-classes")
async def list_soil_classes() -> dict[str, object]:
    """List available soil classes for footing checks."""
    from windcalc.footing import SOIL_CLASSES

    return {
        "soil_classes": [
            {"key": k, "label": label, "lateral_bearing_psf_per_ft": value}
            for k, (label, value) in SOIL_CLASSES.items()
        ]
    }
