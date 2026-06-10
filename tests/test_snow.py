"""Tests for the ASCE 7-22 Chapter 7 snow load module.

Each numeric check is backed by a hand calculation noted in the test.
"""

import pytest

from windcalc.ground_snow_lookup import lookup_ground_snow
from windcalc.schemas import SnowEstimateInput
from windcalc.snow import (
    PM_MAX_PSF,
    calculate_snow,
    drift_height_ft,
    exposure_factor_ce,
    flat_roof_snow_load_psf,
    minimum_snow_load_psf,
    rain_on_snow_surcharge_psf,
    slope_factor_cs,
    snow_density_pcf,
    thermal_factor_ct,
)

# ── Elemental functions ──────────────────────────────────────────────


class TestSnowDensity:
    def test_formula(self):
        """gamma = 0.13 * 40 + 14 = 19.2 pcf."""
        assert abs(snow_density_pcf(40.0) - 19.2) < 0.001

    def test_cap_at_30(self):
        """gamma = 0.13 * 150 + 14 = 33.5 -> capped at 30 pcf."""
        assert snow_density_pcf(150.0) == 30.0

    def test_low_pg(self):
        assert abs(snow_density_pcf(10.0) - 15.3) < 0.001


class TestExposureFactor:
    def test_terrain_c_values(self):
        assert exposure_factor_ce("C", "fully_exposed") == 0.9
        assert exposure_factor_ce("C", "partially_exposed") == 1.0
        assert exposure_factor_ce("C", "sheltered") == 1.1

    def test_terrain_b_sheltered(self):
        assert exposure_factor_ce("B", "sheltered") == 1.2

    def test_terrain_d_fully_exposed(self):
        assert exposure_factor_ce("D", "fully_exposed") == 0.8

    def test_unknown_terrain_raises(self):
        with pytest.raises(KeyError):
            exposure_factor_ce("X", "fully_exposed")


class TestThermalFactor:
    def test_heated(self):
        ct, _ = thermal_factor_ct("heated")
        assert ct == 1.0

    def test_unheated_open(self):
        ct, _ = thermal_factor_ct("unheated_open")
        assert ct == 1.2

    def test_freezer(self):
        ct, _ = thermal_factor_ct("below_freezing")
        assert ct == 1.3

    def test_greenhouse(self):
        ct, _ = thermal_factor_ct("greenhouse_heated")
        assert ct == 0.85

    def test_unknown_falls_back_conservative(self):
        ct, _ = thermal_factor_ct("not_a_key")
        assert ct == 1.2


class TestFlatRoofLoad:
    def test_eq_7_3_1(self):
        """pf = 0.7 * 1.0 * 1.2 * 40 = 33.6 psf (no importance factor
        in ASCE 7-22)."""
        assert abs(flat_roof_snow_load_psf(40.0, 1.0, 1.2) - 33.6) < 0.001


class TestMinimumSnowLoad:
    def test_low_pg_uses_pg(self):
        """pg = 15 <= pm,max (30 for RC II) -> pm = 15."""
        assert minimum_snow_load_psf(15.0, "II", 5.0) == 15.0

    def test_high_pg_capped(self):
        """pg = 60 > pm,max -> pm = pm,max = 30 (RC II)."""
        assert minimum_snow_load_psf(60.0, "II", 5.0) == 30.0

    def test_risk_category_table_7_3_4(self):
        assert PM_MAX_PSF == {"I": 25.0, "II": 30.0, "III": 35.0, "IV": 40.0}
        assert minimum_snow_load_psf(60.0, "IV", 0.0) == 40.0

    def test_not_applicable_above_15_degrees(self):
        assert minimum_snow_load_psf(40.0, "II", 20.0) is None


class TestSlopeFactor:
    def test_low_slope_always_one(self):
        assert slope_factor_cs(0.0, 1.0, False) == 1.0
        assert slope_factor_cs(10.0, 1.2, False) == 1.0

    def test_warm_roof_30_to_70(self):
        """Ct <= 1.1: Cs = 1 - (50 - 30)/40 = 0.5 at 50 degrees."""
        assert abs(slope_factor_cs(50.0, 1.0, False) - 0.5) < 0.001

    def test_cold_slippery_15_55(self):
        """Ct >= 1.2 slippery: Cs = 1 - (40 - 15)/55 = 0.5455 at 40 deg."""
        assert abs(slope_factor_cs(40.0, 1.2, True) - 0.54545) < 0.001

    def test_cold_other_45_25(self):
        """Ct >= 1.2 non-slippery: Cs = 1 - (50 - 45)/25 = 0.8 at 50 deg."""
        assert abs(slope_factor_cs(50.0, 1.2, False) - 0.8) < 0.001

    def test_steep_roof_zero(self):
        assert slope_factor_cs(75.0, 1.0, True) == 0.0


class TestDriftHeight:
    def test_hand_calc(self):
        """ASCE 7-22 drift relation with W2:
        pg = 30, lu = 200, W2 = 0.45, gamma = 17.9
          hd = 1.5 * sqrt(30^0.74 * 200^0.7 * 0.45^1.7 / 17.9)
             = 1.5 * sqrt(12.39 * 40.86 * 0.2575 / 17.9) = 4.04 ft
        """
        hd = drift_height_ft(30.0, 200.0, 0.45)
        assert abs(hd - 4.04) < 0.05

    def test_positive_for_small_inputs(self):
        """The 7-22 relation has no negative lower bound."""
        assert drift_height_ft(5.0, 25.0, 0.25) > 0.0

    def test_increases_with_w2(self):
        assert drift_height_ft(30, 200, 0.65) > drift_height_ft(30, 200, 0.25)

    def test_increases_with_fetch(self):
        assert drift_height_ft(30, 500, 0.45) > drift_height_ft(30, 100, 0.45)

    def test_zero_inputs(self):
        assert drift_height_ft(0, 200, 0.45) == 0.0
        assert drift_height_ft(30, 0, 0.45) == 0.0


class TestRainOnSnow:
    def test_applies_low_pg_flat(self):
        s, applies = rain_on_snow_surcharge_psf(15.0, "II", 0.25, 100.0)
        assert applies
        assert s == 8.0  # increased from 5 psf in ASCE 7-22

    def test_not_applied_above_pm_max(self):
        s, applies = rain_on_snow_surcharge_psf(35.0, "II", 0.25, 100.0)
        assert not applies
        assert s == 0.0

    def test_not_applied_steep(self):
        """Slope threshold = W/50 = 2 degrees for W = 100 ft."""
        _s, applies = rain_on_snow_surcharge_psf(15.0, "II", 3.0, 100.0)
        assert not applies

    def test_zero_pg_excluded(self):
        _s, applies = rain_on_snow_surcharge_psf(0.0, "II", 0.0, 100.0)
        assert not applies


# ── Composite: roof snow ─────────────────────────────────────────────


class TestRoofSnow:
    def _input(self, **kw) -> SnowEstimateInput:
        base = {
            "pg_psf": 40.0,
            "risk_category": "II",
            "w2": 0.55,
            "terrain": "C",
            "roof_exposure": "partially_exposed",
            "thermal_condition": "unheated_open",
            "slope_deg": 0.0,
        }
        base.update(kw)
        return SnowEstimateInput(**base)

    def test_balanced_chain(self):
        """pg=40, Ce=1.0, Ct=1.2: pf = 0.7*1.0*1.2*40 = 33.6 psf;
        flat roof: ps = pf; pm = 30 (separate case);
        design uniform = max(33.6, 30) = 33.6; ASD = 23.52."""
        out = calculate_snow(self._input())
        r = out.roof
        assert r is not None
        assert abs(r.pf_psf - 33.6) < 0.01
        assert abs(r.ps_psf - 33.6) < 0.01
        assert r.pm_psf == 30.0
        assert abs(r.design_uniform_psf - 33.6) < 0.01
        assert abs(r.asd_uniform_psf - 0.7 * 33.6) < 0.01

    def test_balanced_depth(self):
        """depth = ps / gamma = 33.6 / 19.2 = 1.75 ft."""
        out = calculate_snow(self._input())
        assert abs(out.roof.balanced_depth_ft - 1.75) < 0.01

    def test_sloped_slippery_metal_canopy(self):
        """40 deg slippery, Ct=1.2: Cs = 1-(40-15)/55 = 0.5455;
        ps = 0.5455 * 33.6 = 18.33 psf."""
        out = calculate_snow(self._input(slope_deg=40.0, slippery_surface=True))
        assert abs(out.roof.cs - 0.545) < 0.01
        assert abs(out.roof.ps_psf - 18.33) < 0.1
        # pm does not apply above 15 degrees
        assert out.roof.pm_psf is None

    def test_rain_on_snow_included_in_uniform(self):
        """pg=20 (<= 30), dead-flat 12-ft canopy: 8 psf surcharge.
        pf = 0.7*1.0*1.2*20 = 16.8; design uniform = 16.8 + 8 = 24.8."""
        out = calculate_snow(self._input(pg_psf=20.0, eave_to_ridge_ft=12.0))
        r = out.roof
        assert r.rain_on_snow_applies
        assert abs(r.design_uniform_psf - 24.8) < 0.01


# ── Composite: roof-step drift ───────────────────────────────────────


class TestRoofStepDrift:
    def _input(self, **kw) -> SnowEstimateInput:
        base = {
            "pg_psf": 40.0,
            "risk_category": "II",
            "w2": 0.55,
            "thermal_condition": "unheated_open",
            "include_roof_step_drift": True,
            "upper_roof_fetch_ft": 100.0,
            "lower_roof_fetch_ft": 50.0,
            "roof_step_height_ft": 10.0,
        }
        base.update(kw)
        return SnowEstimateInput(**base)

    def test_leeward_governs_long_upper_roof(self):
        out = calculate_snow(self._input())
        d = out.roof_step_drift
        assert d is not None and d.drift_required
        assert d.governing == "leeward"
        assert d.hd_leeward_ft > d.hd_windward_ft
        # Surcharge = gamma x design height
        assert abs(d.drift_surcharge_psf - out.gamma_pcf * d.drift_height_ft) < 0.1

    def test_drift_capped_at_clear_height(self):
        out = calculate_snow(self._input(roof_step_height_ft=4.0))
        d = out.roof_step_drift
        assert d.drift_height_ft <= d.hc_ft + 0.01

    def test_low_step_no_drift(self):
        """hc/hb < 0.2 -> drift not required."""
        out = calculate_snow(self._input(roof_step_height_ft=2.0))
        d = out.roof_step_drift
        assert d is not None
        assert not d.drift_required

    def test_windward_width_6hd(self):
        out = calculate_snow(self._input(upper_roof_fetch_ft=20.0, lower_roof_fetch_ft=500.0))
        d = out.roof_step_drift
        assert d.governing == "windward"
        assert abs(d.drift_width_ft - 6.0 * d.hd_windward_ft) < 0.2


# ── Composite: fence drift ───────────────────────────────────────────


class TestFenceDrift:
    def _input(self, **kw) -> SnowEstimateInput:
        base = {
            "pg_psf": 40.0,
            "risk_category": "II",
            "w2": 0.55,
            "include_roof": False,
            "include_fence_drift": True,
            "fence_height_ft": 8.0,
            "fence_upwind_fetch_ft": 300.0,
        }
        base.update(kw)
        return SnowEstimateInput(**base)

    def test_geometry_hand_calc(self):
        """pg=40, W2=0.55, lu=300, gamma=19.2:
        hd = 1.5*sqrt(40^0.74*300^0.7*0.55^1.7/19.2) = 5.94 ft
        hd_w = 0.75*5.94 = 4.46 ft; ground depth = 40/19.2 = 2.08 ft
        total = 2.08 + 4.46 = 6.54 ft (82% of an 8-ft fence)."""
        out = calculate_snow(self._input())
        f = out.fence_drift
        assert f is not None
        assert abs(f.ground_depth_ft - 2.08) < 0.02
        assert abs(f.surcharge_drift_height_ft - 4.46) < 0.05
        assert abs(f.total_depth_at_fence_ft - 6.54) < 0.05
        assert abs(f.buried_ratio - 0.817) < 0.01
        assert not f.height_limited

    def test_lateral_load_hand_calc(self):
        """Equivalent fluid: F = 0.5 * (1/3) * 19.2 * 6.54^2 = 136.9 plf;
        M = F * d/3 = 136.9 * 2.18 = 298 ft-lb per ft."""
        out = calculate_snow(self._input())
        f = out.fence_drift
        assert abs(f.lateral_force_plf - 136.9) < 2.0
        assert abs(f.lateral_moment_ftlb_per_ft - 298.0) < 5.0

    def test_short_fence_height_limited(self):
        """A 4-ft fence cannot hold the full computed drift."""
        out = calculate_snow(self._input(fence_height_ft=4.0))
        f = out.fence_drift
        assert f.height_limited
        assert f.total_depth_at_fence_ft <= 4.0 + 0.01
        assert f.buried_ratio >= 0.99
        # Fully-buried fence should flag at least YELLOW
        assert out.overall_status in ("YELLOW", "RED")

    def test_post_check_green_for_heavy_post(self):
        out = calculate_snow(
            self._input(
                post_spacing_ft=10.0,
                post_key="6_5_8_PIPE",
            )
        )
        f = out.fence_drift
        assert f.moment_utilization is not None
        assert f.moment_utilization < 0.85
        assert f.status == "GREEN"

    def test_post_check_red_for_light_post(self):
        out = calculate_snow(
            self._input(
                pg_psf=60.0,
                post_spacing_ft=10.0,
                post_key="1_7_8_PIPE",
            )
        )
        f = out.fence_drift
        assert f.moment_utilization is not None
        assert f.moment_utilization > 1.0
        assert f.status == "RED"
        assert out.overall_status == "RED"

    def test_asd_factor_on_post_check(self):
        """Utilization uses 0.7S (ASD) on the strength-level moment."""
        from windcalc.post_catalog import POST_TYPES, allowable_moment_lb_in

        out = calculate_snow(
            self._input(
                post_spacing_ft=10.0,
                post_key="2_7_8_SS40",
            )
        )
        f = out.fence_drift
        m_allow = allowable_moment_lb_in(POST_TYPES["2_7_8_SS40"])
        expected = 0.7 * f.lateral_moment_per_post_ftlb * 12.0 / m_allow
        assert abs(f.moment_utilization - expected) < 0.01


# ── Output structure ─────────────────────────────────────────────────


class TestSnowOutput:
    def test_sections_optional(self):
        out = calculate_snow(
            SnowEstimateInput(
                pg_psf=25.0,
                include_roof=False,
            )
        )
        assert out.roof is None
        assert out.roof_step_drift is None
        assert out.fence_drift is None
        assert out.assumptions

    def test_assumptions_mention_code(self):
        out = calculate_snow(SnowEstimateInput(pg_psf=25.0))
        text = " ".join(out.assumptions)
        assert "ASCE 7-22" in text
        assert "0.7" in text  # ASD factor documented

    def test_mountain_warning(self):
        out = calculate_snow(SnowEstimateInput(pg_psf=150.0))
        assert any("case study" in w.lower() for w in out.warnings)


# ── Ground snow ZIP lookup ───────────────────────────────────────────


class TestGroundSnowLookup:
    def test_buffalo_snowy(self):
        pg, w2, region, _note = lookup_ground_snow("14201", "II")
        assert pg is not None and pg >= 50
        assert w2 is not None and w2 >= 0.45
        assert "New York" in region

    def test_miami_zero(self):
        pg, _w2, region, _note = lookup_ground_snow("33101", "II")
        assert pg == 0
        assert "Florida" in region

    def test_tahoe_case_study(self):
        pg, _w2, _region, note = lookup_ground_snow("96150", "II")
        assert pg is None
        assert "case study" in note.lower() or "site-specific" in note.lower()

    def test_risk_category_scaling(self):
        pg_ii, _, _, _ = lookup_ground_snow("55401", "II")
        pg_iv, _, _, _ = lookup_ground_snow("55401", "IV")
        assert pg_iv > pg_ii

    def test_invalid_zip(self):
        pg, w2, _region, _note = lookup_ground_snow("0", "II")
        assert pg is None and w2 is None
