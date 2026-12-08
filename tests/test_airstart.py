import math

import pytest

from xp_gliding.engine import airstart as a
from xp_gliding.engine.clouds import CloudParams, thinning_from
from xp_gliding.engine.field import Thermal

PARAMS = CloudParams()


def thermal(e, n, birth=0.0, life=1000.0):
    th = Thermal(32.0, -103.0, birth, birth + life, 1.5, 1.5)
    th.e, th.n = e, n
    return th


def test_picks_the_nearest_mature_cloud():
    near, far = thermal(1000.0, 0.0), thermal(5000.0, 0.0)
    th, r = a.pick_cloud([far, near], 0.0, 0.0, 300.0, PARAMS)
    assert th is near and r == 1000.0


def test_skips_a_young_thermal_and_one_about_to_fade():
    young = thermal(500.0, 0.0, birth=250.0)  # 50 s old, of 1000: still growing
    fading = thermal(700.0, 0.0, birth=-450.0)  # fed until 250, 50 s more
    good = thermal(3000.0, 0.0)
    th, _ = a.pick_cloud([young, fading, good], 0.0, 0.0, 300.0, PARAMS)
    assert th is good


def test_the_tug_keeps_its_cloud_while_circling_near_another():
    """Circling A at 350 m, B 400 m from A is nearer on part of the circle: the tug stays on A
    all the way round (ChatGPT's review, 2026-12-05)."""
    a_th, b_th = thermal(0.0, 0.0), thermal(400.0, 0.0)
    b_th.lat += 0.004
    th, _ = a.keep_cloud([a_th, b_th], None, -1000.0, 0.0, 300.0, PARAMS)
    assert th is a_th
    kept = a.thermal_key(th)
    for k in range(36):
        angle = math.radians(10.0 * k)
        e, n = 350.0 * math.cos(angle), 350.0 * math.sin(angle)
        assert a.keep_cloud([a_th, b_th], kept, e, n, 300.0, PARAMS)[0] is a_th
    assert a.pick_cloud([a_th, b_th], 350.0, 0.0, 300.0, PARAMS)[0] is b_th  # nearest alone swaps


def test_the_tug_takes_another_cloud_once_its_own_thins_or_goes():
    a_th, b_th = thermal(0.0, 0.0), thermal(400.0, 0.0, life=3000.0)
    b_th.lat += 0.004
    kept = a.thermal_key(a_th)
    thin = thinning_from(a_th, PARAMS)
    assert a.keep_cloud([a_th, b_th], kept, 0.0, 0.0, thin - 1.0, PARAMS)[0] is a_th  # mature or not
    assert a.keep_cloud([a_th, b_th], kept, 0.0, 0.0, thin + 1.0, PARAMS)[0] is b_th  # A thins
    assert a.keep_cloud([b_th], kept, 0.0, 0.0, thin - 1.0, PARAMS)[0] is b_th  # A gone
    assert a.keep_cloud([a_th], kept, 0.0, 0.0, thin + 1.0, PARAMS) == (None, math.inf)


def test_the_tug_leaves_a_far_cloud_for_one_much_nearer():
    """Kept with no margin, the tug flew on to a cloud 9.7 km away past one 2 km from the field
    that X-Plane's second cloud map brought (seen in X-Plane, 2026-12-05)."""
    far, near = thermal(0.0, 9700.0), thermal(1900.0, 0.0)
    near.lat += 0.004
    kept = a.thermal_key(far)
    assert a.keep_cloud([far, near], kept, 0.0, 0.0, 300.0, PARAMS)[0] is near
    closer = thermal(0.0, 8500.0)  # nearer, but not by the margin
    closer.lat += 0.004
    assert a.keep_cloud([far, closer], kept, 0.0, 0.0, 300.0, PARAMS)[0] is far
    for d in (300.0, 0.0):  # 1.2 km from it, the farthest it circles, another as near as can be
        other = thermal(d, 8500.0)
        other.lat += 0.004
        assert a.keep_cloud([far, other], kept, 0.0, 9700.0 - 1200.0, 300.0, PARAMS)[0] is far


def test_a_thermal_is_told_by_its_place_and_birth_not_the_object():
    th = thermal(0.0, 0.0)
    again = thermal(5.0, 5.0)  # the same thermal, its tile loaded again
    assert a.thermal_key(th) == a.thermal_key(again)
    assert a.keep_cloud([again], a.thermal_key(th), 0.0, 0.0, 300.0, PARAMS)[0] is again


def test_none_when_nothing_fits():
    assert a.pick_cloud([], 0.0, 0.0, 0.0, PARAMS) == (None, math.inf)


def test_placed_on_the_gliders_side_heading_for_the_thermal():
    pe, pn, heading = a.place_near(0.0, 0.0, 5000.0, 0.0, 90.0)
    assert (round(pe), round(pn)) == (1500, 0)
    assert round(heading) == 270


def test_placed_behind_the_glider_when_over_the_centre():
    pe, pn, heading = a.place_near(100.0, 100.0, 100.0, 100.0, 0.0)  # heading north
    assert (round(pe), round(pn)) == (100, -1400)
    assert round(heading) % 360 == 0


def test_start_height():
    assert a.start_height_m(1000.0, 2500.0) == 1900.0
    assert a.start_height_m(1000.0, 1100.0) == 1300.0  # never under 300 m above the ground


class _Cycle:
    """Blue until `ends` (sky time)."""

    def __init__(self, ends):
        self.ends = ends

    def blue(self, lat, lon, birth):
        return birth < self.ends


def test_when_the_blue_morning_ends():
    assert a.clouds_from(_Cycle(1000.0), 0.0, 0.0, 2000.0) == 2000.0  # not blue now
    assert a.clouds_from(_Cycle(3000.0), 0.0, 0.0, 1000.0, step_s=300.0) == 3100.0
    assert a.clouds_from(_Cycle(1e9), 0.0, 0.0, 0.0) is None


def test_at_santiago_the_first_clouds_come_late_in_the_morning():
    # Tobalaba, 1 November, 10:00 local (UTC-3): about 8:35 solar, a blue morning.
    from xp_gliding.engine.field import FieldConfig, sky_named, sky_time
    from xp_gliding.engine.sun import SUN_MIN_DEG
    cycle = FieldConfig(seed=1, day=305, sky=sky_named("wide_carriers"), sun_min_deg=SUN_MIN_DEG,
                        depth_cycle=True).cycle()
    local = 10 * 3600.0
    t = sky_time(local + 3 * 3600.0, local)
    when = a.clouds_from(cycle, -33.455, -70.549, t)
    assert 11 * 3600.0 <= local + (when - t) <= 12 * 3600.0  # about 10:10 solar


def test_the_tug_asks_a_short_lived_cloud_thermal_for_half_its_full_strength():
    assert a.spot_min_left_s(720.0) == pytest.approx(180.0)  # 0.2 to 0.7 of its life at full strength, half of it
    assert a.spot_min_left_s(300.0) == pytest.approx(75.0)
    assert a.spot_min_left_s(1800.0) == a.MIN_LEFT_S
    # A 5 min thermal is worth flying to at some time of its life; with 5 min left asked, never.
    th = Thermal(0.0, 0.0, 0.0, 300.0, 1.5, 1.5)
    th.e, th.n = 0.0, 0.0
    p = CloudParams()
    assert not any(a.pick_cloud([th], 100.0, 0.0, t, p)[0] for t in range(0, 300, 5))
    assert any(a.pick_cloud([th], 100.0, 0.0, t, p, a.spot_min_left_s(300.0))[0] for t in range(0, 300, 5))
