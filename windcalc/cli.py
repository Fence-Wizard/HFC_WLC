"""CLI interface for windcalc."""

import json
from pathlib import Path

import click

from windcalc.engine import calculate_wind_load
from windcalc.report import generate_pdf_report
from windcalc.schemas import FenceSpecs, WindConditions, WindLoadRequest


@click.group()
@click.version_option(version="0.3.0")
def main() -> None:
    """Windcalc - Local-first wind and snow load calculator for fence projects."""
    pass


@main.command()
@click.option(
    "--wind-speed",
    type=float,
    required=True,
    help="Design wind speed V in mph (ASCE 7-22 strength level)",
)
@click.option("--height", type=float, required=True, help="Fence height in feet")
@click.option("--spacing", type=float, required=True, help="Post spacing in feet")
@click.option("--length", type=float, default=None, help="Fence run length in feet")
@click.option(
    "--exposure",
    type=click.Choice(["B", "C", "D"], case_sensitive=False),
    default="C",
    help="Exposure category",
)
@click.option(
    "--fence-type",
    type=str,
    default="chain_link_open",
    help="Fence type key (see /api/v1/fence-types)",
)
@click.option(
    "--risk-category",
    type=click.Choice(["I", "II", "III", "IV"]),
    default="II",
    help="Risk category",
)
@click.option("--kzt", type=float, default=1.0, help="Topographic factor Kzt")
@click.option("--elevation", type=float, default=None, help="Ground elevation in feet (for Ke)")
@click.option("--soil", type=str, default="default", help="Soil class key")
@click.option("--line-post", type=str, default=None, help="Line post key override")
@click.option("--terminal-post", type=str, default=None, help="Terminal post key override")
@click.option("--output", type=click.Path(), help="Output JSON file path")
def estimate(
    wind_speed: float,
    height: float,
    spacing: float,
    length: float | None,
    exposure: str,
    fence_type: str,
    risk_category: str,
    kzt: float,
    elevation: float | None,
    soil: str,
    line_post: str | None,
    terminal_post: str | None,
    output: str | None,
) -> None:
    """ASCE 7-22 wind load estimate (modern engine)."""
    from windcalc.engine import calculate
    from windcalc.schemas import EstimateInput

    inp = EstimateInput(
        wind_speed_mph=wind_speed,
        height_total_ft=height,
        post_spacing_ft=spacing,
        fence_length_ft=length,
        exposure=exposure.upper(),  # type: ignore[arg-type]
        fence_type=fence_type,
        risk_category=risk_category,  # type: ignore[arg-type]
        kzt=kzt,
        ground_elevation_ft=elevation,
        soil_type=soil,
        line_post_key=line_post,
        terminal_post_key=terminal_post,
    )
    result = calculate(inp)
    payload = json.dumps(result.model_dump(), indent=2)
    if output:
        Path(output).write_text(payload)
        click.echo(f"Results saved to {output}")
    else:
        click.echo(payload)


@main.command()
@click.option(
    "--pg", type=float, required=True, help="Ground snow load pg in psf (ASCE 7-22 strength level)"
)
@click.option(
    "--risk-category",
    type=click.Choice(["I", "II", "III", "IV"]),
    default="II",
    help="Risk category",
)
@click.option(
    "--w2", type=float, default=0.50, help="Winter wind parameter W2 (ASCE 7-22 Fig. 7.6-1)"
)
@click.option(
    "--terrain",
    type=click.Choice(["B", "C", "D"], case_sensitive=False),
    default="C",
    help="Terrain category for Ce",
)
@click.option(
    "--roof-exposure",
    type=click.Choice(["fully_exposed", "partially_exposed", "sheltered"]),
    default="partially_exposed",
    help="Roof exposure for Ce",
)
@click.option(
    "--thermal",
    type=str,
    default="unheated_open",
    help="Thermal condition key (heated, unheated_open, ...)",
)
@click.option("--slope", type=float, default=0.0, help="Roof slope in degrees")
@click.option("--slippery", is_flag=True, help="Slippery roof surface")
@click.option(
    "--fence-height",
    type=float,
    default=None,
    help="Fence height in feet (enables the fence drift assessment)",
)
@click.option(
    "--fetch", type=float, default=300.0, help="Upwind ground fetch for the fence drift (ft)"
)
@click.option(
    "--post-spacing", type=float, default=None, help="Post spacing for the lateral snow check (ft)"
)
@click.option(
    "--post-key", type=str, default=None, help="Post catalog key for the lateral snow check"
)
@click.option("--output", type=click.Path(), help="Output JSON file path")
def snow(
    pg: float,
    risk_category: str,
    w2: float,
    terrain: str,
    roof_exposure: str,
    thermal: str,
    slope: float,
    slippery: bool,
    fence_height: float | None,
    fetch: float,
    post_spacing: float | None,
    post_key: str | None,
    output: str | None,
) -> None:
    """ASCE 7-22 snow load estimate (roof snow + fence drift)."""
    from windcalc.schemas import SnowEstimateInput
    from windcalc.snow import calculate_snow

    inp = SnowEstimateInput(
        pg_psf=pg,
        risk_category=risk_category,  # type: ignore[arg-type]
        w2=w2,
        terrain=terrain.upper(),  # type: ignore[arg-type]
        roof_exposure=roof_exposure,  # type: ignore[arg-type]
        thermal_condition=thermal,
        slope_deg=slope,
        slippery_surface=slippery,
        include_fence_drift=fence_height is not None,
        fence_height_ft=fence_height,
        fence_upwind_fetch_ft=fetch,
        post_spacing_ft=post_spacing,
        post_key=post_key,
    )
    result = calculate_snow(inp)
    payload = json.dumps(result.model_dump(), indent=2)
    if output:
        Path(output).write_text(payload)
        click.echo(f"Results saved to {output}")
    else:
        click.echo(payload)


@main.command()
@click.option("--height", type=float, required=True, help="Fence height in feet")
@click.option("--width", type=float, required=True, help="Fence width in feet")
@click.option("--material", type=str, required=True, help="Fence material")
@click.option("--location", type=str, required=True, help="Installation location")
@click.option("--wind-speed", type=float, required=True, help="Design wind speed in mph")
@click.option("--exposure", type=str, default="B", help="Exposure category (A, B, C, D)")
@click.option("--importance", type=float, default=1.0, help="Importance factor")
@click.option("--project-name", type=str, help="Project name")
@click.option("--output", type=click.Path(), help="Output JSON file path")
def calculate(
    height: float,
    width: float,
    material: str,
    location: str,
    wind_speed: float,
    exposure: str,
    importance: float,
    project_name: str | None,
    output: str | None,
) -> None:
    """Calculate wind load for a fence project."""
    fence = FenceSpecs(height=height, width=width, material=material, location=location)
    wind = WindConditions(
        wind_speed=wind_speed,
        exposure_category=exposure,
        importance_factor=importance,
    )
    request = WindLoadRequest(fence=fence, wind=wind, project_name=project_name)

    result = calculate_wind_load(request)

    result_dict = result.model_dump()

    if output:
        output_path = Path(output)
        output_path.write_text(json.dumps(result_dict, indent=2))
        click.echo(f"Results saved to {output}")
    else:
        click.echo(json.dumps(result_dict, indent=2))


@main.command()
@click.argument("input_file", type=click.Path(exists=True))
@click.option("--output", type=click.Path(), help="Output PDF file path")
def report(input_file: str, output: str | None) -> None:
    """Generate PDF report from calculation results."""
    input_path = Path(input_file)
    data = json.loads(input_path.read_text())

    output_path = output or "wind_load_report.pdf"

    generate_pdf_report(data, output_path)
    click.echo(f"Report generated: {output_path}")


@main.command()
def serve() -> None:
    """Start the FastAPI server (wizard UI + JSON API)."""
    import uvicorn

    click.echo("Starting Windcalc server on http://localhost:8000")
    click.echo("  Wizard UI:  http://localhost:8000/")
    click.echo("  JSON API:   http://localhost:8000/api/")
    uvicorn.run("app.application:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()
