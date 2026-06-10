# Windcalc - Wind & Snow Load Calculator for Fence Projects

A local-first structural load calculator designed for fence projects, providing ASCE 7-22 wind and snow load estimates based on fence specifications and site conditions.

## Features

### Wind (ASCE 7-22 Chapters 26 & 29)
- **Full ASCE 7-22 velocity pressure chain** - revised Table 26.11-1 terrain constants, topographic factor Kzt, ground elevation factor Ke (Table 26.9-1), Kd applied in the force equation per the 7-22 restructuring
- **Correct Figure 29.3-1 force coefficients** - Case A with bilinear s/h x B/s interpolation, porosity reduction factor `1-(1-eps)^1.5` (Note 2), and **Case C end-zone pressures** for terminal/corner posts of mostly-solid fences
- **Correct tributary widths** - interior line posts carry one full bay; end/terminal posts carry a half bay at the end-zone pressure
- **ASD member checks** - 0.6W demand vs `Mn/1.67` with Mn per AISC 360 F8 (plastic capacity for compact pipe, local buckling classification)
- **IBC 1807.3.2.1 footing embedment** - iterative solution with S1 evaluated at d/3, isolated-pole 2x lateral-bearing increase (IBC 1806.3.4), constrained option
- **Serviceability** - tip deflection at the 10-yr MRI service wind (0.42W per ASCE 7-22 CC.2.2), L/60 default limit
- **Capacity-based max spacing** - bending- and deflection-limited spacing per post, with manufacturer CSV tables taking priority when present

### Snow (ASCE 7-22 Chapter 7) - NEW
- **Balanced roof snow** - `pf = 0.7 Ce Ct pg` (importance factor eliminated in 7-22), slope factor Cs per the revised Figure 7.4-1, minimum low-slope load pm per Table 7.3-4, snow density per Eq. 7.7-1
- **Rain-on-snow surcharge** - 8 psf where `pg <= pm,max` and slope < W/50 (Section 7.10)
- **Drift loads with the new winter wind parameter W2** - `hd = 1.5 sqrt(pg^0.74 lu^0.70 W2^1.7 / gamma)`, leeward/windward roof-step drifts, 6hd windward width
- **Fence drift assessment** - fences act as snow fences; estimates the ground drift banked against the fence (depth, extent, % of fence buried) and the **lateral snow load** on posts (equivalent-fluid model, ASD 0.7S bending check)
- **ZIP-based ground snow + W2 estimation aid** with site-specific (case-study) region flags

### Platform
- **Step-by-Step Wizard UI** - wind wizard, snow calculator, and concrete takeoff with tabbed navigation
- **JSON REST API** - `/api/v1/estimate`, `/api/v1/snow-estimate`, lookups, multi-segment projects
- **Dual Post Analysis** - separate line and terminal post results with utilization bars and live what-if controls
- **Risk Classification** - GREEN / YELLOW / RED status (85% / 100% utilization bands)
- **PDF Reports** - wind and snow calculation reports with full ASCE 7-22 breakdowns and assumptions
- **CLI** - `windcalc estimate` and `windcalc snow` commands
- **Local-First** - all calculations run locally, no cloud dependency
- **Embeddable** - designed to be embedded inside the Fence Wizard PM Tools and Resources section

## Requirements

- Python 3.11+

## Installation

```bash
# Clone the repository
git clone https://github.com/Fence-Wizard/HFC_WLC.git
cd HFC_WLC

# Install with pip
pip install -e .

# Install with development dependencies
pip install -e ".[dev]"

# Set up pre-commit hooks
pre-commit install
```

## Quick Start

### Wizard UI (recommended for field use)

```bash
# Start the server
uvicorn app.application:app --reload

# Or via CLI
windcalc serve
```

Open http://localhost:8000 in your browser:
- **Wind Load** - wind speed/exposure (with ZIP auto-fill and ASCE 7 map references), geometry, job info, results with live what-if controls and PDF download
- **Snow Load** - ground snow (ZIP auto-fill), roof snow for canopies/enclosures, roof-step drift, fence drift and lateral snow check
- **Concrete** - hole schedule takeoff with waste allowance

### CLI

```bash
# ASCE 7-22 wind estimate (JSON output)
windcalc estimate --wind-speed 115 --height 8 --spacing 10 \
  --exposure C --fence-type chain_link_open --risk-category II

# ASCE 7-22 snow estimate with fence drift check
windcalc snow --pg 40 --w2 0.55 --fence-height 8 \
  --post-spacing 10 --post-key 2_7_8_SS40

# Start the full server (wizard + API)
windcalc serve
```

### Python API

```python
from windcalc import EstimateInput, SnowEstimateInput, calculate, calculate_snow

# Wind
out = calculate(EstimateInput(
    wind_speed_mph=115,
    height_total_ft=8,
    post_spacing_ft=10,
    exposure="C",
    fence_type="chain_link_open",
    risk_category="II",
    fence_length_ft=200,        # enables B/s and Case C end zones
    ground_elevation_ft=5280,   # enables Ke
))
print(f"Pressure: {out.shared.pressure_psf} psf")
print(f"Line post load: {out.shared.line_post_load_lb} lb (full bay)")
print(f"Terminal post load: {out.shared.terminal_post_load_lb} lb (half bay)")
print(f"Line post: {out.line.recommended.post_label}  [{out.line.status}]")
print(f"Terminal post: {out.terminal.recommended.post_label}  [{out.terminal.status}]")

# Snow
snow = calculate_snow(SnowEstimateInput(
    pg_psf=40, risk_category="II", w2=0.55,
    include_fence_drift=True, fence_height_ft=8,
    fence_upwind_fetch_ft=300, post_spacing_ft=10, post_key="2_7_8_SS40",
))
print(f"Roof snow ps: {snow.roof.ps_psf} psf")
print(f"Snow depth at fence: {snow.fence_drift.total_depth_at_fence_ft} ft")
print(f"Lateral snow utilization: {snow.fence_drift.moment_utilization}")
```

### JSON REST API

```bash
# Wind
curl -X POST "http://localhost:8000/api/v1/estimate" \
  -H "Content-Type: application/json" \
  -d '{"wind_speed_mph": 115, "height_total_ft": 8, "post_spacing_ft": 10,
       "exposure": "C", "fence_type": "chain_link_open", "risk_category": "II"}'

# Snow
curl -X POST "http://localhost:8000/api/v1/snow-estimate" \
  -H "Content-Type: application/json" \
  -d '{"pg_psf": 40, "risk_category": "II", "w2": 0.55,
       "include_fence_drift": true, "fence_height_ft": 8,
       "post_spacing_ft": 10, "post_key": "2_7_8_SS40"}'
```

#### API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Wind wizard Step 1 (HTML) |
| `/snow` | GET | Snow load calculator (HTML) |
| `/snow/review` | POST | Snow results page |
| `/snow/download` | POST | Snow PDF report |
| `/concrete` | GET | Concrete takeoff (HTML) |
| `/review` | POST | Wind results & risk classification |
| `/download` | GET | Wind PDF report download |
| `/api/v1/estimate` | POST | ASCE 7-22 wind load estimate |
| `/api/v1/snow-estimate` | POST | ASCE 7-22 snow load estimate |
| `/api/v1/project` | POST | Multi-segment project analysis |
| `/api/v1/concrete-estimate` | POST | Concrete takeoff |
| `/api/v1/wind-speed-lookup` | GET | Approximate wind speed by ZIP |
| `/api/v1/ground-snow-lookup` | GET | Approximate ground snow + W2 by ZIP |
| `/api/v1/snow-parameters` | GET | Thermal/terrain option lists |
| `/api/v1/fence-types` | GET | Fence types with solidity ratios |
| `/api/v1/post-types` | GET | Post catalog |
| `/api/v1/soil-classes` | GET | IBC Table 1806.2 soil classes |
| `/api/calculate` | POST | Legacy simplified calculation (deprecated) |
| `/health`, `/api/health` | GET | Health checks |

## Engineering Methodology

All wind and snow loads are **strength level** per the ASCE 7-22 maps;
member and footing checks apply the ASD combination factors (0.6W, 0.7S).

| Check | Method |
|---|---|
| Velocity pressure | `qz = 0.00256 Kz Kzt Ke V^2` (Eq. 26.10-1, 7-22 terrain constants) |
| Design pressure | `p = qz G Cf Kd` (Sec. 29.3); `Cf = CfA(B/s, s/h=1) x (1-(1-eps)^1.5)` |
| End zones | Fig. 29.3-1 Case C x `(1.8 - s/h)` within one height of free ends (eps > 0.7) |
| Post bending | ASD 0.6W at 0.5H (open) / 0.55H (solid) vs `Mn/1.67`, Mn per AISC 360 F8 |
| Deflection | 0.42W (10-yr MRI, CC.2.2), `PL^3/(8EI)`, limit L/60 |
| Footing | IBC 1807.3.2.1 nonconstrained, S1 at d/3 (iterative), 2x isolated-pole |
| Roof snow | `pf = 0.7 Ce Ct pg`; `ps = Cs pf`; pm per Table 7.3-4 |
| Drifts | `hd = 1.5 sqrt(pg^0.74 lu^0.70 W2^1.7 / gamma)`; windward 0.75hd, width 6hd |
| Fence snow bank | Windward drift at the fence + Rankine equivalent-fluid lateral load (advisory) |

Every output includes the full assumption list so results can be traced
line-by-line against the standard.

## Fence Wizard Integration

Windcalc is embedded inside the Fence Wizard application as the
**PM Tools and Resources** section under the **Estimating** menu (alongside
Customers). The Fence Wizard frontend renders the wizard via an iframe that
points at this service's deployed URL.

### Configuring the Fence Wizard side

```bash
NEXT_PUBLIC_HFC_WLC_URL=https://hfc-windload-wizard.onrender.com
```

When the variable is unset, the PM Tools page renders a fallback message and
a link to the source repository instead of the embedded wizard.

### Configuring this service

Allow the Fence Wizard origin to call `/api/*` endpoints by adding it to the
`WINDCALC_CORS_ORIGINS` environment variable:

```bash
WINDCALC_CORS_ORIGINS='["https://fence-wizard.onrender.com","https://staging.fencewizard.app"]'
```

## Configuration

All settings are managed via environment variables (prefix `WINDCALC_`) or a `.env` file:

| Variable | Default | Description |
|---|---|---|
| `WINDCALC_HOST` | `0.0.0.0` | Server bind address |
| `WINDCALC_PORT` | `8000` | Server port |
| `WINDCALC_STRICT_FOOTING` | `false` | Raise errors instead of warnings for missing footing data |
| `WINDCALC_REPORT_DIR` | `~/Windload Reports` | Directory for generated PDF reports |
| `WINDCALC_CORS_ORIGINS` | `["http://localhost:3000", ...]` | Allowed CORS origins |

## Development

```bash
make test        # pytest with coverage
make lint        # ruff check
make format      # ruff format + autofix
make typecheck   # mypy (fully typed, zero errors)
make docker-build && make docker-run
```

## Project Structure

```
HFC_WLC/
├── app/                       # Web application
│   ├── application.py         # Unified FastAPI app (entry point)
│   ├── main.py                # Wizard UI routes (wind / snow / concrete)
│   ├── static/                # CSS, images
│   └── templates/             # Jinja2 HTML templates
├── windcalc/                  # Core calculation package
│   ├── api.py                 # JSON REST API routes
│   ├── asce7.py               # ASCE 7-22 wind: Kz/Ke/qz, Fig 29.3-1 Cf
│   ├── snow.py                # ASCE 7-22 Chapter 7 snow loads
│   ├── engine.py              # Wind load engine (tributaries, checks)
│   ├── post_catalog.py        # Post catalog, AISC F8 capacity, spacing
│   ├── footing.py             # IBC 1807.3.2.1 embedment
│   ├── ground_snow_lookup.py  # ZIP -> pg / W2 estimation aid
│   ├── wind_speed_lookup.py   # ZIP -> V estimation aid
│   ├── quantities.py          # Material takeoff
│   ├── concrete.py            # Concrete takeoff
│   ├── risk.py                # GREEN/YELLOW/RED classification
│   ├── report.py              # PDF generation (wind + snow)
│   ├── schemas.py             # Pydantic models
│   ├── cli.py                 # CLI (estimate / snow / serve)
│   └── settings.py            # pydantic-settings configuration
└── tests/                     # 230+ tests with hand-calculated checks
```

## Technologies

- **FastAPI** / **Pydantic v2** / **pydantic-settings**
- **ReportLab** (PDF), **Pandas** (export), **Click** (CLI)
- **Ruff** (lint + format), **mypy** (strict typing), **Pytest**
- **Docker**

## Disclaimer

This tool provides preliminary wind and snow load estimates for fence
projects based on ASCE 7-22 calculations. These estimates help field teams
prioritize and plan - **they do not replace engineering calculations**.
Ground snow loads and wind speeds must be verified with the ASCE Hazard
Tool (ascehazardtool.org) or project drawings. Always consult a licensed
structural engineer for final designs and local code compliance.
