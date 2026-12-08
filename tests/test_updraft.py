"""Allen (2006) model: check case from the paper, then the engine's deviations."""

import math

import pytest

from xp_gliding.engine import updraft as u

# Paper check case (Section VI, Appendix A): mean day, z/zi = 0.2,
# five updrafts on the diagonal of a 1000 m x 1000 m area.
WSTAR, ZI, Z = 2.56, 1401.0, 280.0
AREA = 1000.0 * 1000.0


def check_case_profile(**options):
    r2 = u.mean_outer_radius(Z / ZI, ZI)
    n = round(0.6 * AREA / (ZI * r2))
    at = n * math.pi * r2 ** 2
    we = -(at * u.mean_updraft(Z / ZI, WSTAR)) / (AREA - at)
    centres = [k * 1000.0 / (n + 1) for k in range(1, n + 1)]
    # Fig. 12: cross-section at x = 170 m, y = 0..390 m, nearest updraft.
    profile = {}
    for y in range(0, 400, 10):
        r = min(math.hypot(170.0 - c, y - c) for c in centres)
        profile[y] = u.updraft_velocity(r, Z, ZI, WSTAR, we=we, **options)
    return r2, n, we, profile


def test_paper_check_case_numbers():
    r2, n, we, _ = check_case_profile()
    assert r2 == pytest.approx(79.4, abs=0.05)  # "yielded 79.4 m"
    assert n == 5  # "was five"
    assert we == pytest.approx(-0.128, abs=0.001)  # Fig. 12 far field


def test_paper_fig12_exact_mode():
    # Values read from the paper's Fig. 12 (grid of 0.5 m/s, read to ~0.03).
    _, _, _, w = check_case_profile(blend_shapes=False, stretch_everywhere=False)
    read_from_fig12 = {80: -0.11, 90: 0.12, 100: 0.45, 140: 2.41, 150: 2.63,
                       170: 2.72, 200: 2.15, 230: 0.57, 250: -0.04, 300: -0.13}
    for y, expected in read_from_fig12.items():
        assert w[y] == pytest.approx(expected, abs=0.03), y


def test_default_mode_stays_close_to_paper():
    _, _, _, exact = check_case_profile(blend_shapes=False, stretch_everywhere=False)
    _, _, _, smooth = check_case_profile()
    assert max(abs(exact[y] - smooth[y]) for y in exact) < 0.1
    assert smooth[170] == pytest.approx(exact[170], abs=0.01)


def test_fig10_profiles_without_environment_sink():
    # Fig. 10 (w* 2.56, zi 1401, no environment sink): centre values and the
    # ~ -0.1 m/s ring at z/zi = 0.6 and 0.8.
    centre = {0.2: 2.74, 0.4: 2.43, 0.6: 1.67, 0.8: 0.65}
    for zzi, expected in centre.items():
        w0 = u.updraft_velocity(0.0, zzi * ZI, ZI, WSTAR, blend_shapes=False)
        assert w0 == pytest.approx(expected, abs=0.05), zzi
    for zzi in (0.6, 0.8):
        ring = min(u.updraft_velocity(r, zzi * ZI, ZI, WSTAR) for r in range(100, 250, 2))
        assert ring == pytest.approx(-0.1, abs=0.03), zzi
    ring_low = min(u.updraft_velocity(r, 0.4 * ZI, ZI, WSTAR) for r in range(100, 250, 2))
    assert ring_low == 0.0  # no toroid below z/zi = 0.5


def test_mean_updraft_shape():
    # Eq. 11: maximum ~0.45 w* "at approximately 0.25" (exactly z/zi = 1/4.4),
    # negative above 1/1.1.
    best = max((u.mean_updraft(k / 1000, 1.0), k / 1000) for k in range(1, 1000))
    assert best[0] == pytest.approx(0.45, abs=0.01)
    assert best[1] == pytest.approx(1 / 4.4, abs=0.001)
    assert u.mean_updraft(0.92, 1.0) < 0.0 < u.mean_updraft(0.9, 1.0)


def test_outside_layer_is_zero():
    for z in (-10.0, 0.0, ZI, ZI + 500.0):
        assert u.updraft_velocity(0.0, z, ZI, WSTAR, we=-0.2) == 0.0
    assert u.environment_sink(ZI + 1.0, ZI, WSTAR, 1e-6) == 0.0


def test_the_sink_between_updrafts_can_be_capped_where_they_would_cover_everything():
    rbar = u.mean_outer_radius(Z / ZI, ZI)
    dense = 2.0 / (math.pi * rbar * rbar)  # twice the whole area
    with pytest.raises(ValueError):
        u.environment_sink(Z, ZI, WSTAR, dense)
    at_half = 0.5 / (math.pi * rbar * rbar)
    assert u.environment_sink(Z, ZI, WSTAR, dense, max_frac=0.5) == u.environment_sink(Z, ZI, WSTAR, at_half)
    assert u.environment_sink(Z, ZI, WSTAR, at_half * 0.5, max_frac=0.5) == u.environment_sink(Z, ZI, WSTAR, at_half * 0.5)


def test_blended_shapes_are_continuous_in_height():
    # Climbing through a shape-table boundary must not make lift jump. On the
    # mean day r2 crosses the first boundary (r1/r2 = 0.195) at z ~ 62 m, where
    # the paper's nearest-row rule jumps by ~0.17 m/s at r = 30 m.
    r = 30.0
    zs = [20.0 + k * 0.25 for k in range(800)]
    w = [u.updraft_velocity(r, z, ZI, WSTAR) for z in zs]
    assert max(abs(b - a) for a, b in zip(w, w[1:])) < 0.01
    jumps = [u.updraft_velocity(r, z, ZI, WSTAR, blend_shapes=False) for z in zs]
    assert max(abs(b - a) for a, b in zip(jumps, jumps[1:])) > 0.1


def test_stretch_everywhere_removes_step_at_core_radius():
    zzi = 0.3
    r2 = u.mean_outer_radius(zzi, ZI)
    r1 = u.core_ratio(r2) * r2
    we = -0.3
    inside = u.updraft_velocity(r1 - 1e-6, zzi * ZI, ZI, WSTAR, we=we)
    outside = u.updraft_velocity(r1 + 1e-6, zzi * ZI, ZI, WSTAR, we=we)
    assert inside == pytest.approx(outside, abs=1e-4)
    paper_in = u.updraft_velocity(r1 - 1e-6, zzi * ZI, ZI, WSTAR, we=we, stretch_everywhere=False)
    paper_out = u.updraft_velocity(r1 + 1e-6, zzi * ZI, ZI, WSTAR, we=we, stretch_everywhere=False)
    assert abs(paper_in - paper_out) > 1e-3


def test_influence_radius_covers_the_profile():
    for zzi in (0.1, 0.3, 0.6, 0.85):
        z = zzi * ZI
        reach = u.influence_radius(z, ZI)
        we = -0.2
        assert u.updraft_velocity(reach, z, ZI, WSTAR, we=we) == pytest.approx(we, abs=1e-9)
        assert u.updraft_velocity(reach * 2, z, ZI, WSTAR, we=we) == pytest.approx(we, abs=1e-9)

# --- The stretch (Neon's audit of the thermals, 2026-12-07) ---------------------------------------

SW, SZI = 3.0, 2000.0  # the audit's day: w* 3 m/s, zi 2000 m

def _flux(stretch, z, rgain=1.34, wgain=1.36, steps=3000):
    """The air an updraft lifts (m3/s), no environment sink."""
    reach = u.influence_radius(z, SZI, rgain) * max(stretch, 1.0)
    h = reach / steps
    return sum(u.updraft_velocity((k + 0.5) * h, z, SZI, SW, wgain, rgain, stretch=stretch)
               * 2.0 * math.pi * (k + 0.5) * h * h for k in range(steps))


def _stretched_shape_and_all(r, z, stretch, we=0.0, rgain=1.34, wgain=1.36):
    return u.updraft_velocity(r / stretch, z, SZI, SW, wgain, rgain, we)


def test_row_flux_is_the_integral_of_each_row():
    for row in range(len(u.SHAPE_R1R2)):
        fine = u._row_flux(row, steps=20000)
        assert u.ROW_FLUX[row] == pytest.approx(fine, rel=1e-5)
    assert u.ROW_FLUX[0] < u.ROW_FLUX[-1]  # a pointier bell lifts less for one peak


def test_no_stretch_and_a_narrowing_are_as_before():
    for z in (200.0, 750.0, 1500.0):
        for r in (0.0, 40.0, 120.0, 250.0, 400.0):
            assert u.updraft_velocity(r, z, SZI, SW, 1.2, 1.1, -0.2, stretch=1.0) == \
                u.updraft_velocity(r, z, SZI, SW, 1.2, 1.1, -0.2)
            assert u.updraft_velocity(r, z, SZI, SW, 1.2, 1.1, -0.2, stretch=0.75) == \
                pytest.approx(u.updraft_velocity(r / 0.75, z, SZI, SW, 1.2, 1.1, -0.2))


@pytest.mark.parametrize("stretch", [1.5, 2.0, 2.5])
@pytest.mark.parametrize("z", [390.0, 750.0, 1300.0])
def test_a_stretch_keeps_the_air_lifted_and_the_width(stretch, z):
    """As much air as the same updraft stretched shape and all, so the sink between thermals
    (`field.mean_flux_gain`) stays right; as wide; its peak higher."""
    shape_and_all = stretch * stretch * _flux(1.0, z)
    assert _flux(stretch, z) == pytest.approx(shape_and_all, rel=0.01)
    _, r2 = u.core_radii(z, SZI, 1.34)
    assert u.core_radii(z, SZI, 1.34, stretch)[1] == pytest.approx(stretch * r2)
    assert u.updraft_velocity(1.3 * stretch * r2, z, SZI, SW, 1.36, 1.34, stretch=stretch) <= 0.0
    peak = u.updraft_velocity(0.0, z, SZI, SW, 1.36, 1.34, stretch=stretch)
    assert 1.05 * _stretched_shape_and_all(0.0, z, stretch) < peak < 1.35 * _stretched_shape_and_all(0.0, z, stretch)


def test_a_stretch_just_over_one_changes_nothing_much():
    for r in (0.0, 60.0, 150.0):
        assert u.updraft_velocity(r, 750.0, SZI, SW, stretch=1.0001) == \
            pytest.approx(u.updraft_velocity(r, 750.0, SZI, SW), rel=1e-3)


def _circle(stretch, off_m, radius_m=110.0, z=750.0, shape_and_all=False):
    """Mean lift round a circle, and how much it swings (max - min)."""
    vals = []
    for k in range(72):
        a = 2.0 * math.pi * k / 72
        r = math.hypot(radius_m * math.cos(a) + off_m, radius_m * math.sin(a))
        vals.append(_stretched_shape_and_all(r, z, stretch, -0.15) if shape_and_all
                    else u.updraft_velocity(r, z, SZI, SW, 1.36, 1.34, -0.15, stretch=stretch))
    return sum(vals) / len(vals), max(vals) - min(vals)


@pytest.mark.parametrize("stretch", [2.0, 2.5])
def test_a_wide_thermal_says_which_way_its_core_is(stretch):
    """A circle 110 m in radius, 30 m off the core, met the same lift all round in a
    thermal stretched shape and all: ±0.03-0.07 m/s. With the core kept it swings 2.5 times more,
    and the circle centred climbs at least as well."""
    centred_old, _ = _circle(stretch, 0.0, shape_and_all=True)
    centred, _ = _circle(stretch, 0.0)
    _, swing_old = _circle(stretch, 30.0, shape_and_all=True)
    _, swing = _circle(stretch, 30.0)
    assert swing > 2.5 * swing_old
    assert swing > 0.5
    assert centred >= centred_old
    # And off the core it pays to move: the centred circle climbs best.
    assert _circle(stretch, 30.0)[0] < centred and _circle(stretch, 60.0)[0] < _circle(stretch, 30.0)[0]
