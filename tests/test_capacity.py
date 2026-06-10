"""Tests for section capacities, footing embedment, and spacing limits.

Covers the engineering upgrades:
- AISC 360 F8 flexural capacity (plastic Z for compact pipe).
- Approximate C-shape section properties.
- IBC 1807.3.2.1 iterative footing embedment (S1 at d/3, isolated
  pole increase).
- Capacity-based maximum spacing.
"""

import math

import pytest

from windcalc.footing import compute_footing_check
from windcalc.post_catalog import (
    POST_TYPES,
    allowable_moment_lb_in,
    channel_section_properties_approx,
    compute_max_spacing_structural,
    compute_moment_check,
    nominal_moment_pipe_lb_in,
    plastic_section_modulus_pipe,
    post_section_properties,
    section_modulus_pipe,
)

# ── Section properties ───────────────────────────────────────────────


class TestPlasticModulus:
    def test_hand_calc_2_3_8_ss40(self):
        """Z = (D^3 - d^3)/6 = (2.375^3 - 2.115^3)/6 = 0.6557 in^3."""
        z = plastic_section_modulus_pipe(2.375, 0.130)
        expected = (2.375**3 - 2.115**3) / 6.0
        assert z == pytest.approx(expected, rel=1e-9)
        assert abs(z - 0.6557) < 0.001

    def test_z_exceeds_s(self):
        """Plastic modulus exceeds elastic modulus (shape factor ~1.3)."""
        for key in ("2_3_8_SS40", "2_7_8_SS40", "4_0_PIPE"):
            p = POST_TYPES[key]
            z = plastic_section_modulus_pipe(p.od_in, p.wall_in)
            s = section_modulus_pipe(p.od_in, p.wall_in)
            assert 1.2 < z / s < 1.45


class TestAiscF8:
    def test_all_catalog_pipes_compact(self):
        """Every cataloged pipe is compact: D/t <= 0.07 E/Fy,
        so Mn = Mp = Fy Z."""
        for key, p in POST_TYPES.items():
            if p.od_in is None or p.wall_in is None:
                continue
            dt = p.od_in / p.wall_in
            limit = 0.07 * 29_000_000.0 / (p.fy_ksi * 1000.0)
            assert dt <= limit, f"{key} unexpectedly noncompact"
            mn, cls = nominal_moment_pipe_lb_in(p.od_in, p.wall_in, p.fy_ksi)
            assert cls == "compact"
            z = plastic_section_modulus_pipe(p.od_in, p.wall_in)
            assert mn == pytest.approx(p.fy_ksi * 1000.0 * z, rel=1e-9)

    def test_slender_pipe_reduced(self):
        """A very thin tube (D/t = 250) is slender: Mn = 0.33E/(D/t) S."""
        mn, cls = nominal_moment_pipe_lb_in(10.0, 0.04, 50.0)
        assert cls == "slender"
        s = section_modulus_pipe(10.0, 0.04)
        fcr = 0.33 * 29_000_000.0 / 250.0
        assert mn == pytest.approx(fcr * s, rel=1e-6)

    def test_allowable_is_mn_over_omega(self):
        p = POST_TYPES["2_7_8_SS40"]
        mn, _ = nominal_moment_pipe_lb_in(p.od_in, p.wall_in, p.fy_ksi)
        assert allowable_moment_lb_in(p) == pytest.approx(mn / 1.67, rel=1e-9)


class TestCShapeProperties:
    def test_channel_approximation(self):
        """1-7/8 x 1-5/8 x 0.105 channel, thin-wall model x 0.85:
        web I = 0.105 * 1.77^3/12 = 0.0485
        flanges = 2 * (1.5725 * 0.105) * 0.885^2 = 0.2586
        Ix = 0.307 * 0.85 = 0.261; Sx = 0.261 / 0.9375 = 0.278 in^3."""
        ix, sx = channel_section_properties_approx(1.875, 1.625, 0.105)
        assert abs(ix - 0.261) < 0.005
        assert abs(sx - 0.278) < 0.005

    def test_c_shapes_now_have_bending_checks(self):
        """C-shapes previously skipped bending checks entirely
        (silently OK).  They now use computed approximate properties."""
        m_demand, m_allow, _ok = compute_moment_check(
            "C_1_7_8_X_1_5_8_X_105",
            6.0,
            400.0,
        )
        assert m_allow > 0
        assert m_demand > 0

    def test_all_posts_have_section_properties(self):
        for key, p in POST_TYPES.items():
            props = post_section_properties(p)
            assert props is not None, f"{key} missing section properties"
            s, z, i = props
            assert s > 0 and z > 0 and i > 0


# ── Moment check (ASD) ───────────────────────────────────────────────


class TestMomentCheck:
    def test_asd_demand(self):
        """M_a = 0.6 * P * (0.5 * h * 12)."""
        m_demand, _m_allow, _ok = compute_moment_check("2_3_8_SS40", 8.0, 1000.0)
        assert m_demand == pytest.approx(0.6 * 1000.0 * 0.5 * 96.0, rel=1e-9)

    def test_solid_lever_arm(self):
        m_open, _, _ = compute_moment_check(
            "2_3_8_SS40",
            8.0,
            1000.0,
            lever_arm_factor=0.5,
        )
        m_solid, _, _ = compute_moment_check(
            "2_3_8_SS40",
            8.0,
            1000.0,
            lever_arm_factor=0.55,
        )
        assert m_solid == pytest.approx(m_open * 1.1, rel=1e-9)


# ── Footing (IBC 1807.3.2.1) ─────────────────────────────────────────


class TestFootingIterative:
    def test_s1_evaluated_at_one_third_depth(self):
        """Verify the converged depth satisfies the IBC equation with
        S1 = s * (d/3) * 2 (isolated pole)."""
        fc = compute_footing_check(
            load_per_post_lb=1000.0,
            height_above_grade_ft=8.0,
            footing_diameter_in=12.0,
            embedment_depth_in=36.0,
            soil_class="sand",  # 150 psf/ft
        )
        d = fc.min_embedment_ft
        p_asd = 0.6 * 1000.0
        s1 = 150.0 * 2.0 * d / 3.0
        a = 2.34 * p_asd / (s1 * 1.0)
        d_check = 0.5 * a * (1.0 + math.sqrt(1.0 + 4.36 * 4.0 / a))
        assert d == pytest.approx(d_check, abs=0.02)

    def test_isolated_pole_factor_reduces_depth(self):
        deep = compute_footing_check(
            500.0,
            8.0,
            12.0,
            36.0,
            "sand",
            isolated_pole_factor=1.0,
        )
        shallow = compute_footing_check(
            500.0,
            8.0,
            12.0,
            36.0,
            "sand",
            isolated_pole_factor=2.0,
        )
        assert shallow.min_embedment_ft < deep.min_embedment_ft

    def test_constrained_shallower_than_nonconstrained(self):
        """A slab-restrained post requires less embedment."""
        free = compute_footing_check(500.0, 8.0, 12.0, 36.0, "sand")
        fixed = compute_footing_check(
            500.0,
            8.0,
            12.0,
            36.0,
            "sand",
            constrained=True,
        )
        assert fixed.min_embedment_ft < free.min_embedment_ft

    def test_better_soil_less_embedment(self):
        clay = compute_footing_check(500.0, 8.0, 12.0, 36.0, "clay")
        gravel = compute_footing_check(500.0, 8.0, 12.0, 36.0, "gravel")
        assert gravel.min_embedment_ft < clay.min_embedment_ft

    def test_utilization_consistent_with_ok(self):
        fc = compute_footing_check(200.0, 6.0, 12.0, 48.0, "gravel")
        assert fc.footing_ok == (fc.utilization <= 1.0)

    def test_larger_diameter_helps(self):
        small = compute_footing_check(800.0, 8.0, 10.0, 36.0, "sand")
        big = compute_footing_check(800.0, 8.0, 24.0, 36.0, "sand")
        assert big.min_embedment_ft < small.min_embedment_ft


# ── Capacity-based max spacing ───────────────────────────────────────


class TestMaxSpacingStructural:
    def test_returns_breakdown(self):
        res = compute_max_spacing_structural(
            post_key="2_7_8_SS40",
            pressure_psf=14.0,
            height_ft=8.0,
        )
        assert res is not None
        assert res.governing_ft == min(res.spacing_bending_ft, res.spacing_deflection_ft)
        assert res.governed_by in ("bending", "deflection")

    def test_bending_spacing_hand_calc(self):
        """s_bend = M_allow / (0.6 p h (0.5 L)):
        2-7/8 SS40: Z = 1.180 in^3, Mn = 59,011 lb-in, allow = 35,337.
        p = 14 psf, h = 8 ft, L = 96 in:
        s = 35337 / (0.6 * 14 * 8 * 0.5 * 96) = 10.95 ft."""
        res = compute_max_spacing_structural(
            post_key="2_7_8_SS40",
            pressure_psf=14.0,
            height_ft=8.0,
        )
        assert abs(res.spacing_bending_ft - 10.95) < 0.15

    def test_stronger_post_more_spacing(self):
        small = compute_max_spacing_structural("2_3_8_SS40", 14.0, 8.0)
        big = compute_max_spacing_structural("4_0_PIPE", 14.0, 8.0)
        assert big.governing_ft > small.governing_ft

    def test_higher_pressure_less_spacing(self):
        low = compute_max_spacing_structural("2_7_8_SS40", 10.0, 8.0)
        high = compute_max_spacing_structural("2_7_8_SS40", 30.0, 8.0)
        assert high.governing_ft < low.governing_ft
