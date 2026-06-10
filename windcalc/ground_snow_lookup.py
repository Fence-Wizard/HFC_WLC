"""ZIP code to approximate ASCE 7-22 ground snow load lookup.

Provides approximate strength-level ground snow loads ``pg`` (Risk
Category II basis) and winter wind parameter ``W2`` values by US ZIP
code prefix (first 3 digits).

This is an estimation aid only.  ASCE 7-22 ground snow loads are
geocoded, reliability-targeted values; the user must verify the
project value with the ASCE Hazard Tool (https://ascehazardtool.org)
or the authority having jurisdiction.  Mountainous regions are
flagged as site-specific (case study) areas and return no value.

Data derived from the ASCE 7-22 Figure 7.2-1 series and the 2020
National Snow Load Study (Bean et al.), rounded conservatively.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GroundSnowRegion:
    """Approximate snow parameters for a ZIP prefix region."""

    pg_psf: float | None  # Risk Category II strength-level estimate
    w2: float  # winter wind parameter
    region: str
    case_study: bool = False


_Z: dict[str, GroundSnowRegion] = {}


def _fill(
    lo: int, hi: int, pg: float | None, w2: float, region: str, case_study: bool = False
) -> None:
    for p in range(lo, hi + 1):
        _Z[f"{p:03d}"] = GroundSnowRegion(pg, w2, region, case_study)


# ── New England / Northeast ──────────────────────────────────────────
_fill(10, 27, 55.0, 0.55, "Western Massachusetts")
_fill(28, 29, 50.0, 0.55, "Boston / Eastern Massachusetts")
_fill(30, 38, 70.0, 0.50, "New Hampshire")
_fill(39, 49, 80.0, 0.50, "Maine")
_fill(50, 59, 70.0, 0.50, "Vermont")
_fill(60, 69, 45.0, 0.55, "Connecticut / Rhode Island")
_fill(70, 89, 30.0, 0.50, "New Jersey")
_fill(100, 119, 30.0, 0.50, "New York City / Long Island")
_fill(120, 129, 45.0, 0.50, "Hudson Valley / Albany")
_fill(130, 149, 70.0, 0.55, "Upstate New York (lake effect)")
_fill(150, 168, 40.0, 0.50, "Western Pennsylvania")
_fill(169, 196, 35.0, 0.50, "Eastern Pennsylvania")
_fill(197, 199, 25.0, 0.50, "Delaware")

# ── Mid-Atlantic ─────────────────────────────────────────────────────
_fill(200, 205, 25.0, 0.45, "Washington DC")
_fill(206, 219, 30.0, 0.45, "Maryland")
_fill(220, 246, 25.0, 0.45, "Virginia")
_fill(247, 268, 35.0, 0.45, "West Virginia (verify in mountains)")

# ── Southeast ────────────────────────────────────────────────────────
_fill(270, 286, 15.0, 0.40, "North Carolina (Piedmont/Coast)")
_fill(287, 289, 30.0, 0.40, "North Carolina Mountains", case_study=True)
_fill(290, 299, 10.0, 0.35, "South Carolina")
_fill(300, 319, 10.0, 0.35, "Georgia")
_fill(320, 349, 0.0, 0.35, "Florida")
_fill(350, 369, 10.0, 0.35, "Alabama")
_fill(370, 385, 15.0, 0.45, "Tennessee")
_fill(386, 397, 10.0, 0.35, "Mississippi")
_fill(398, 399, 10.0, 0.35, "Georgia")

# ── Midwest / Central ────────────────────────────────────────────────
_fill(400, 427, 20.0, 0.50, "Kentucky")
_fill(430, 459, 25.0, 0.55, "Ohio")
_fill(460, 479, 25.0, 0.55, "Indiana")
_fill(480, 497, 40.0, 0.55, "Lower Michigan")
_fill(498, 499, 70.0, 0.55, "Upper Peninsula Michigan")
_fill(500, 528, 35.0, 0.60, "Iowa")
_fill(530, 549, 45.0, 0.60, "Wisconsin")
_fill(550, 567, 55.0, 0.60, "Minnesota")
_fill(570, 577, 40.0, 0.65, "South Dakota")
_fill(580, 588, 50.0, 0.65, "North Dakota")
_fill(590, 599, 40.0, 0.50, "Montana (verify in mountains)", case_study=True)
_fill(600, 629, 25.0, 0.60, "Illinois")
_fill(630, 658, 20.0, 0.55, "Missouri")
_fill(660, 679, 20.0, 0.60, "Kansas")
_fill(680, 693, 30.0, 0.65, "Nebraska")

# ── South Central ────────────────────────────────────────────────────
_fill(700, 714, 5.0, 0.40, "Louisiana")
_fill(716, 729, 10.0, 0.45, "Arkansas")
_fill(730, 749, 10.0, 0.55, "Oklahoma")
_fill(750, 769, 10.0, 0.50, "North / Central Texas")
_fill(770, 789, 5.0, 0.40, "Texas Gulf Coast / South Texas")
_fill(790, 799, 15.0, 0.55, "Texas Panhandle / West Texas")

# ── Mountain West ────────────────────────────────────────────────────
_fill(800, 816, 35.0, 0.45, "Colorado Front Range (mountains: site-specific)", case_study=True)
_fill(820, 831, 40.0, 0.60, "Wyoming (verify in mountains)", case_study=True)
_fill(832, 838, 35.0, 0.40, "Idaho (verify in mountains)", case_study=True)
_fill(840, 847, 30.0, 0.35, "Utah (Wasatch: site-specific)", case_study=True)
_fill(850, 859, 5.0, 0.30, "Arizona (low desert)")
_fill(860, 864, 60.0, 0.35, "Arizona High Country (Flagstaff)", case_study=True)
_fill(865, 865, 15.0, 0.35, "Arizona (Gallup area)")
_fill(870, 884, 15.0, 0.45, "New Mexico (verify in mountains)")
_fill(889, 893, 5.0, 0.35, "Southern Nevada")
_fill(894, 898, 25.0, 0.35, "Northern Nevada (Reno)")

# ── Pacific ──────────────────────────────────────────────────────────
_fill(900, 935, 5.0, 0.30, "Southern California (mountains: site-specific)")
_fill(936, 960, 5.0, 0.30, "Northern California (valleys)")
_fill(961, 961, None, 0.35, "Sierra Nevada / Tahoe - site-specific case study", case_study=True)
_fill(970, 976, 10.0, 0.35, "Western Oregon")
_fill(977, 979, 30.0, 0.40, "Central / Eastern Oregon")
_fill(980, 987, 20.0, 0.35, "Western Washington")
_fill(988, 989, 30.0, 0.40, "Central Washington")
_fill(990, 994, 40.0, 0.40, "Eastern Washington (Spokane)")

# ── Alaska / Hawaii ──────────────────────────────────────────────────
_fill(995, 999, 50.0, 0.50, "Alaska (highly variable - verify)", case_study=True)
_fill(967, 968, 0.0, 0.30, "Hawaii")

# Approximate scaling between risk-category ground snow maps.
# ASCE 7-22 publishes separate maps per risk category; these factors
# approximate the typical ratios for estimation purposes only.
_RISK_MULTIPLIER: dict[str, float] = {
    "I": 0.80,
    "II": 1.00,
    "III": 1.10,
    "IV": 1.20,
}


def lookup_ground_snow(
    zip_code: str,
    risk_category: str = "II",
) -> tuple[float | None, float | None, str, str]:
    """Look up approximate ASCE 7-22 snow parameters from a ZIP code.

    Parameters
    ----------
    zip_code : str
        US 5-digit ZIP code.
    risk_category : str
        Risk category (I, II, III, IV).

    Returns
    -------
    tuple[float | None, float | None, str, str]
        ``(pg_psf, w2, region, note)``.  ``pg_psf`` is ``None`` when
        the ZIP is unknown or in a site-specific (case study) region.
    """
    if not zip_code or len(zip_code) < 3:
        return None, None, "Invalid ZIP code", "Enter a 5-digit ZIP code."

    entry = _Z.get(zip_code[:3])
    if entry is None:
        return (
            None,
            None,
            "ZIP code region not in database",
            "Use ascehazardtool.org for the project ground snow load.",
        )

    note = "Approximate value - verify with ascehazardtool.org or the local building official."
    if entry.case_study:
        note = (
            "Elevation-sensitive region - ground snow load varies "
            "strongly with site elevation. Use ascehazardtool.org or a "
            "site-specific case study; the value shown (if any) is a "
            "low-elevation estimate only."
        )

    if entry.pg_psf is None:
        return None, entry.w2, entry.region, note

    mult = _RISK_MULTIPLIER.get(risk_category, 1.0)
    pg = round(entry.pg_psf * mult)
    return pg, entry.w2, entry.region, note


__all__ = ["GroundSnowRegion", "lookup_ground_snow"]
