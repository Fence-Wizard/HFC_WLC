"""Tests for ASCE 7-22 wind load calculations.

Each test includes a hand-calculated verification so the values
can be checked against the standard or a spreadsheet.

ASCE 7-22 specifics under test:
- Table 26.11-1 terrain constants (revised in 7-22) with the 2.41
  coefficient: B (7.5, 3280), C (9.8, 2460), D (11.5, 1935).
- qz per Eq. 26.10-1 WITHOUT Kd (Kd moved to the force equation).
- Ground elevation factor Ke (Table 26.9-1).
- Figure 29.3-1 Case A force coefficients (s/h = 1 row) and the
  porosity reduction factor (Note 2).
- Case C end-zone coefficients with the (1.8 - s/h) reduction.
"""

import math

import pytest

from windcalc.asce7 import (
    CF_SOLID_LONG_FENCE,
    FENCE_TYPES,
    G_RIGID,
    KD_FENCE,
    compute_cf,
    compute_cf_case_a,
    compute_cf_case_c_end,
    compute_cf_solid,
    compute_design_pressure,
    compute_ke,
    compute_kz,
    compute_qz,
    porosity_reduction_factor,
)

# ── Kz Verification ─────────────────────────────────────────────────


class TestComputeKz:
    """Verify Kz against ASCE 7-22 Table 26.10-1 values."""

    def test_exposure_b_at_15ft(self):
        # Kz = 2.41 * (15/3280)^(2/7.5) = 0.573 ~ 0.57
        kz = compute_kz(15.0, "B")
        assert round(kz, 2) == 0.57

    def test_exposure_c_at_15ft(self):
        # Kz = 2.41 * (15/2460)^(2/9.8) = 0.851 ~ 0.85
        kz = compute_kz(15.0, "C")
        assert round(kz, 2) == 0.85

    def test_exposure_d_at_15ft(self):
        # Kz = 2.41 * (15/1935)^(2/11.5) = 1.035 ~ 1.03-1.04
        kz = compute_kz(15.0, "D")
        assert abs(kz - 1.035) < 0.01

    def test_below_15ft_uses_15ft(self):
        """Heights below 15 ft should use z = 15 ft (ASCE 7 minimum)."""
        kz_8ft = compute_kz(8.0, "C")
        kz_15ft = compute_kz(15.0, "C")
        assert kz_8ft == kz_15ft

    def test_exposure_c_at_20ft(self):
        # Kz = 2.41 * (20/2460)^(2/9.8) = 0.903 ~ 0.90
        kz = compute_kz(20.0, "C")
        assert round(kz, 2) == 0.90

    def test_exposure_c_at_25ft(self):
        kz = compute_kz(25.0, "C")
        expected = 2.41 * (25.0 / 2460.0) ** (2.0 / 9.8)
        assert abs(kz - expected) < 1e-6

    def test_exposure_b_at_30ft_matches_published(self):
        """ASCE 7-22 published Kz for Exposure B at 30 ft is 0.69
        (reduced from 0.70 in 7-16)."""
        kz = compute_kz(30.0, "B")
        assert round(kz, 2) == 0.69

    def test_kz_increases_with_height(self):
        kz_15 = compute_kz(15.0, "C")
        kz_30 = compute_kz(30.0, "C")
        kz_50 = compute_kz(50.0, "C")
        assert kz_15 < kz_30 < kz_50

    def test_kz_increases_with_exposure(self):
        """For same height, D > C > B."""
        kz_b = compute_kz(15.0, "B")
        kz_c = compute_kz(15.0, "C")
        kz_d = compute_kz(15.0, "D")
        assert kz_b < kz_c < kz_d

    def test_invalid_exposure_raises(self):
        with pytest.raises(KeyError):
            compute_kz(15.0, "X")


# ── Ke Verification ─────────────────────────────────────────────────


class TestComputeKe:
    """Ground elevation factor per Table 26.9-1, Note 2."""

    def test_sea_level_is_one(self):
        assert compute_ke(0.0) == 1.0
        assert compute_ke(None) == 1.0

    def test_published_value_1000ft(self):
        # Ke = e^(-0.0000362 * 1000) = 0.9644 ~ 0.96
        assert abs(compute_ke(1000.0) - 0.9644) < 0.001

    def test_published_value_5000ft(self):
        # Ke = e^(-0.0000362 * 5000) = 0.8344 ~ 0.83
        assert abs(compute_ke(5000.0) - 0.834) < 0.001

    def test_below_sea_level_clamped(self):
        """Below sea level Ke is clamped to 1.0 (conservative)."""
        assert compute_ke(-200.0) == 1.0


# ── qz Verification ─────────────────────────────────────────────────


class TestComputeQz:
    """Verify velocity pressure against hand calculations.

    Per ASCE 7-22, qz = 0.00256 Kz Kzt Ke V^2 (Kd is applied in the
    force equation, not in qz).
    """

    def test_120mph_exp_c_8ft(self):
        """
        Hand calc for 120 mph, Exposure C, 8 ft fence:
          Kz = 0.8511 (z = 15 ft minimum)
          qz = 0.00256 * 0.8511 * 1.0 * 1.0 * 120^2 = 31.37 psf
        """
        qz = compute_qz(120.0, 8.0, "C")
        assert abs(qz - 31.37) < 0.3

    def test_150mph_exp_d_12ft(self):
        """
        Hand calc for 150 mph, Exposure D, 12 ft fence:
          Kz = 1.0352 (z = 15 ft minimum)
          qz = 0.00256 * 1.0352 * 1.0 * 1.0 * 150^2 = 59.63 psf
        """
        qz = compute_qz(150.0, 12.0, "D")
        assert abs(qz - 59.63) < 0.5

    def test_kzt_multiplier(self):
        """Topographic factor should scale qz linearly."""
        qz_flat = compute_qz(120.0, 8.0, "C", kzt=1.0)
        qz_hill = compute_qz(120.0, 8.0, "C", kzt=1.5)
        assert abs(qz_hill / qz_flat - 1.5) < 0.01

    def test_ke_multiplier(self):
        """Ground elevation factor should scale qz linearly."""
        qz_sea = compute_qz(120.0, 8.0, "C", ke=1.0)
        qz_denver = compute_qz(120.0, 8.0, "C", ke=compute_ke(5280.0))
        assert qz_denver < qz_sea
        assert abs(qz_denver / qz_sea - compute_ke(5280.0)) < 0.001

    def test_qz_proportional_to_v_squared(self):
        qz_100 = compute_qz(100.0, 8.0, "C")
        qz_200 = compute_qz(200.0, 8.0, "C")
        assert abs(qz_200 / qz_100 - 4.0) < 0.01


# ── Cf Verification (Figure 29.3-1) ──────────────────────────────────


class TestComputeCfCaseA:
    """Case A force coefficients for a ground-mounted wall (s/h = 1)."""

    def test_cf_long_fence(self):
        """B/s >= 10 at s/h = 1 gives Cf = 1.30 per Figure 29.3-1."""
        assert compute_cf_case_a(20.0) == 1.30
        assert compute_cf_case_a(45.0) == 1.30
        assert compute_cf_case_a(100.0) == 1.30

    def test_cf_default_long_fence(self):
        """Default (no B/s) assumes a long run: Cf = 1.30."""
        assert compute_cf_solid() == CF_SOLID_LONG_FENCE == 1.30

    def test_cf_increases_for_short_walls(self):
        """Per Figure 29.3-1 (s/h = 1), Cf INCREASES as B/s decreases:
        1.30 (long) -> 1.40 (B/s = 2) -> 1.80 (B/s <= 0.05)."""
        assert compute_cf_case_a(2.0) == 1.40
        assert compute_cf_case_a(1.0) == 1.45
        assert compute_cf_case_a(0.05) == 1.80
        assert compute_cf_case_a(0.5) > compute_cf_case_a(5.0)

    def test_cf_interpolation_bs(self):
        """B/s = 7.5 interpolates between 1.35 (5) and 1.30 (10)."""
        cf = compute_cf_case_a(7.5)
        assert abs(cf - 1.325) < 0.001

    def test_cf_sh_interpolation(self):
        """s/h = 0.95 interpolates between the 0.9 and 1.0 rows."""
        cf_10 = compute_cf_case_a(20.0, clearance_ratio_sh=1.0)  # 1.30
        cf_09 = compute_cf_case_a(20.0, clearance_ratio_sh=0.9)  # 1.40
        cf_095 = compute_cf_case_a(20.0, clearance_ratio_sh=0.95)
        assert cf_10 < cf_095 < cf_09


class TestPorosityReduction:
    """Porosity reduction factor per Figure 29.3-1, Note 2."""

    def test_solid(self):
        assert porosity_reduction_factor(1.0) == 1.0

    def test_zero(self):
        assert porosity_reduction_factor(0.0) == 0.0

    def test_published_example(self):
        """75% solid: 1 - (0.25)^1.5 = 0.875."""
        assert abs(porosity_reduction_factor(0.75) - 0.875) < 0.001

    def test_chain_link(self):
        """35% solid chain link: 1 - (0.65)^1.5 = 0.4759 - note this is
        MORE conservative than the old linear epsilon scaling (0.35)."""
        r = porosity_reduction_factor(0.35)
        assert abs(r - 0.4759) < 0.001
        assert r > 0.35

    def test_cf_with_solidity(self):
        """Net Cf = Case A Cf x reduction factor."""
        cf = compute_cf(0.35)  # open chain link, long run
        expected = 1.30 * (1.0 - 0.65**1.5)
        assert abs(cf - expected) < 0.001

    def test_cf_solid_fence(self):
        assert compute_cf(1.0) == CF_SOLID_LONG_FENCE

    def test_cf_zero_solidity(self):
        assert compute_cf(0.0) == 0.0


class TestComputeCfCaseC:
    """Case C end-zone coefficients (terminal/corner posts)."""

    def test_not_applicable_below_bs_2(self):
        assert compute_cf_case_c_end(1.5) is None

    def test_bs_2_ground_mounted(self):
        """B/s = 2, region 0-s: 2.25 x (1.8 - 1.0) = 1.80."""
        cf = compute_cf_case_c_end(2.0, clearance_ratio_sh=1.0)
        assert abs(cf - 1.80) < 0.001

    def test_bs_10_ground_mounted(self):
        """B/s = 10: 3.75 x 0.8 = 3.00."""
        cf = compute_cf_case_c_end(10.0, clearance_ratio_sh=1.0)
        assert abs(cf - 3.00) < 0.001

    def test_interpolation_bs_20(self):
        """B/s = 20 interpolates 4.00 (13) to 4.30 (45): ~4.066 x 0.8."""
        cf = compute_cf_case_c_end(20.0, clearance_ratio_sh=1.0)
        assert abs(cf - 4.066 * 0.8) < 0.01

    def test_end_zone_exceeds_case_a(self):
        """End-zone pressure always exceeds the interior Case A value."""
        for bs in (2.0, 5.0, 10.0, 30.0):
            assert compute_cf_case_c_end(bs) > compute_cf_case_a(bs)


# ── Full Design Pressure ─────────────────────────────────────────────


class TestDesignPressure:
    def test_solid_fence_120mph_exp_c(self):
        """
        Full hand calc for solid fence, 120 mph, Exp C, 8 ft, long run:
          Kz = 0.8511, Kzt = Ke = 1.0
          qz = 0.00256 * 0.8511 * 14400 = 31.37 psf
          G = 0.85, Cf = 1.30 (Fig 29.3-1, s/h=1, long), Kd = 0.85
          p = 31.37 * 0.85 * 1.30 * 0.85 = 29.46 psf
        """
        dp = compute_design_pressure(
            wind_speed_mph=120.0,
            height_ft=8.0,
            exposure="C",
            solidity=1.0,
            fence_type="solid_panel",
        )
        assert abs(dp.design_pressure_psf - 29.46) < 0.5
        assert dp.kd == KD_FENCE
        assert dp.g == G_RIGID
        assert dp.cf_solid == CF_SOLID_LONG_FENCE
        assert dp.solidity == 1.0
        # Solid fence: resultant above mid-height
        assert dp.lever_arm_factor == 0.55

    def test_open_chain_link_120mph_exp_c(self):
        """
        Open chain link (eps = 0.35), 120 mph, Exp C, 8 ft:
          qz = 31.37 psf
          Cf = 1.30 x (1 - 0.65^1.5) = 0.6186
          p = 31.37 * 0.85 * 0.6186 * 0.85 = 14.02 psf
        """
        dp = compute_design_pressure(
            wind_speed_mph=120.0,
            height_ft=8.0,
            exposure="C",
            solidity=0.35,
            fence_type="chain_link_open",
        )
        assert abs(dp.design_pressure_psf - 14.02) < 0.3
        assert dp.solidity == 0.35
        # Open fence: uniform pressure resultant at mid-height
        assert dp.lever_arm_factor == 0.50
        # No Case C end zone for open fences
        assert dp.cf_end is None

    def test_solid_fence_has_end_zone(self):
        """Mostly-solid fence with known length gets Case C end zone."""
        dp = compute_design_pressure(
            wind_speed_mph=120.0,
            height_ft=8.0,
            exposure="C",
            solidity=1.0,
            fence_type="solid_panel",
            aspect_ratio_bs=25.0,
        )
        assert dp.cf_end is not None
        assert dp.design_pressure_end_psf is not None
        assert dp.design_pressure_end_psf > dp.design_pressure_psf

    def test_exposure_b_reduces_pressure(self):
        dp_b = compute_design_pressure(120.0, 8.0, "B", 1.0)
        dp_c = compute_design_pressure(120.0, 8.0, "C", 1.0)
        assert dp_b.design_pressure_psf < dp_c.design_pressure_psf

    def test_exposure_d_increases_pressure(self):
        dp_c = compute_design_pressure(120.0, 8.0, "C", 1.0)
        dp_d = compute_design_pressure(120.0, 8.0, "D", 1.0)
        assert dp_d.design_pressure_psf > dp_c.design_pressure_psf

    def test_elevation_reduces_pressure(self):
        dp_sea = compute_design_pressure(120.0, 8.0, "C", 1.0)
        dp_denver = compute_design_pressure(120.0, 8.0, "C", 1.0, ground_elevation_ft=5280.0)
        assert dp_denver.design_pressure_psf < dp_sea.design_pressure_psf
        assert abs(dp_denver.ke - math.exp(-0.0000362 * 5280.0)) < 0.001

    def test_short_run_higher_pressure_than_long(self):
        """Per Figure 29.3-1 (s/h = 1), short walls see HIGHER Cf."""
        dp_short = compute_design_pressure(120.0, 8.0, "C", 1.0, aspect_ratio_bs=2.0)
        dp_long = compute_design_pressure(120.0, 8.0, "C", 1.0, aspect_ratio_bs=30.0)
        assert dp_short.design_pressure_psf > dp_long.design_pressure_psf


# ── Fence Types ──────────────────────────────────────────────────────


class TestFenceTypes:
    def test_all_fence_types_have_valid_solidity(self):
        for key, ft in FENCE_TYPES.items():
            assert 0.0 < ft.solidity <= 1.0, f"{key} has invalid solidity"

    def test_chain_link_open_solidity(self):
        assert FENCE_TYPES["chain_link_open"].solidity == 0.35

    def test_solid_panel_solidity(self):
        assert FENCE_TYPES["solid_panel"].solidity == 1.0

    def test_ornamental_picket_present(self):
        assert "ornamental_picket" in FENCE_TYPES
