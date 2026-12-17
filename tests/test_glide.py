"""The Glide Computer's glide readings (nav/glide.py): E, DH, ReqE and VMG, and with a polar and a
MacCready, DDH and TTG."""

import math

import pytest

from xp_gliding.nav.geodesy import destination
from xp_gliding.nav.glide import (MAX_LD, WINDOW_S, GlideRatio, arrival, height_over, leg_speed,
                                  required_ld, vmg)
from xp_gliding.nav.polar import ASG29_B21, ASG29_B21_NG, ASK21_LAMINAR, Polar

HOME = (-33.40, -70.60)


def glide(ratio, seconds, speed_ms=25.0, bearing=30.0, start_msl=2000.0, t0=0.0):
    """A straight glide at a ratio, a sample a second."""
    e = GlideRatio()
    for i in range(seconds + 1):
        lat, lon = destination(HOME[0], HOME[1], bearing, speed_ms * i)
        e.add(t0 + i, lat, lon, start_msl - speed_ms * i / ratio)
    return e


def test_e_is_the_ground_flown_over_the_height_lost():
    assert glide(30.0, 60).ld == pytest.approx(30.0, rel=1e-3)
    assert glide(12.0, 60).ld == pytest.approx(12.0, rel=1e-3)


def test_e_looks_back_over_its_window_only():
    e = GlideRatio()
    for i in range(121):
        lat, lon = destination(HOME[0], HOME[1], 0.0, 25.0 * i)
        # 10:1 for the first minute, then 40:1
        msl = 2000.0 - 2.5 * min(i, 60) - 0.625 * max(i - 60, 0)
        e.add(float(i), lat, lon, msl)
    assert e.ld == pytest.approx(40.0, rel=1e-3)


def test_no_e_while_climbing_or_level_or_too_soon():
    e = GlideRatio()
    for i in range(61):
        lat, lon = destination(HOME[0], HOME[1], 0.0, 25.0 * i)
        e.add(float(i), lat, lon, 1000.0 + 0.5 * i)
    assert e.ld is None
    assert glide(30.0, int(WINDOW_S * 0.4)).ld is None  # less than half the window: not yet
    assert glide(1000.0, 60).ld is None  # above MAX_LD


def test_e_starts_over_when_time_goes_back():
    e = glide(30.0, 60, t0=100.0)
    lat, lon = destination(HOME[0], HOME[1], 0.0, 100.0)
    e.add(5.0, lat, lon, 1500.0)
    assert e.ld is None


def test_e_starts_over_after_a_jump():
    # Placed a few kilometres away on X-Plane's map, 500 m lower: no glide ratio from that.
    e = glide(30.0, 60)
    far = destination(HOME[0], HOME[1], 200.0, 5000.0)
    e.add(61.0, far[0], far[1], 1440.0)
    assert e.ld is None
    for i in range(1, 61):  # then a glide at 20:1 from there: E is that glide's alone
        lat, lon = destination(far[0], far[1], 90.0, 25.0 * i)
        e.add(61.0 + i, lat, lon, 1440.0 - 1.25 * i)
    assert e.ld == pytest.approx(20.0, rel=1e-3)


def test_height_over_and_required_ld():
    assert height_over(1500.0, 600.0) == 900.0
    assert height_over(1500.0, None) is None
    assert required_ld(9000.0, 900.0) == pytest.approx(10.0)
    assert required_ld(9000.0, 0.0) is None and required_ld(9000.0, -50.0) is None
    assert required_ld(9000.0, 9000.0 / (MAX_LD + 1)) is None
    assert required_ld(None, 900.0) is None


def test_vmg_is_the_ground_speed_along_the_bearing():
    assert vmg(30.0, 90.0, 90.0) == pytest.approx(30.0)
    assert vmg(30.0, 150.0, 90.0) == pytest.approx(15.0)
    assert vmg(30.0, 270.0, 90.0) == pytest.approx(-30.0)
    assert vmg(30.0, 350.0, 10.0) == pytest.approx(30.0 * 0.9396926)
    assert vmg(30.0, None, 10.0) is None


def test_e_starts_over_after_a_gap_in_its_samples():
    # The computer closed ten minutes, then opened again: E is the glide since, never the gap's.
    e = glide(30.0, 60)
    start = destination(HOME[0], HOME[1], 30.0, 25.0 * 600)
    for i in range(30):
        lat, lon = destination(start[0], start[1], 30.0, 25.0 * i)
        e.add(660.0 + i, lat, lon, 1000.0 - 1.25 * i)
        if i < WINDOW_S / 2:
            assert e.ld is None  # not enough of the new glide yet
    assert e.ld == pytest.approx(20.0, rel=1e-3)
    assert e._samples[-1][0] - e._samples[0][0] < WINDOW_S


# --- DDH and TTG -----------------------------------------------------------------------------
# A polar made for hand calculation: sink(u) = 0.5 + 0.01 (u - 20)^2 (u in m/s, at sea level), least
# sink 0.5 m/s at 20 m/s. Its cubic fits the parabola exactly. At MacCready m, a headwind h and no
# crosswind, the best speed makes (sink + m) / (u - h) least: sink'(u) (u - h) = sink(u) + m, which
# with y = u - 20 is 0.01 y^2 + 0.02 (20 - h) y - (0.5 + m) = 0.
PARABOLA = Polar(tuple((u * 3.6, 0.5 + 0.01 * (u - 20.0) ** 2) for u in (20, 22.5, 25, 27.5, 30, 35, 40, 45, 50)),
                 500.0, 0.85, 90.0)


def by_hand(mc, head, dist):
    """(speed m/s, sink m/s, height needed m, time s) for one leg, from the quadratic above."""
    b = 0.02 * (20.0 - head)
    y = (-b + math.sqrt(b * b + 4 * 0.01 * (0.5 + mc))) / (2 * 0.01)
    u = 20.0 + y
    sink = 0.5 + 0.01 * y * y
    return u, sink, dist * sink / (u - head), dist / (u - head)


def test_the_parabola_by_hand_in_still_air():
    u, sink, need, time_s = by_hand(0.0, 0.0, 10000.0)
    assert u == pytest.approx(math.sqrt(450.0), abs=1e-9)  # the tangent from the origin
    assert need == pytest.approx(242.6, abs=0.1) and time_s == pytest.approx(471.4, abs=0.1)
    ias, ground, s = leg_speed(PARABOLA, 0.0, 0.0, 0.0, 500.0, 1.0)
    assert ias / 3.6 == pytest.approx(u, abs=0.003) and ground == pytest.approx(u, abs=0.003)
    assert s == pytest.approx(sink, abs=1e-4)
    ddh, ttg = arrival(PARABOLA, 0.0, 500.0, [(10000.0, 45.0)], None, 0.0, 500.0, 1.0)[:2]
    assert ddh == pytest.approx(500.0 - need, abs=0.05) and ttg == pytest.approx(time_s, abs=0.05)


@pytest.mark.parametrize("mc", [0.0, 1.0, 2.5])
@pytest.mark.parametrize("head", [-8.0, -5.0, 0.0, 5.0, 8.0])
def test_ddh_and_ttg_against_the_hand_calculation(mc, head):
    """A head wind (wind from the course) or a tail wind (from behind), 10 km, 1000 m over the target."""
    _, _, need, time_s = by_hand(mc, head, 10000.0)
    course = 30.0
    wind_from = course if head >= 0.0 else course + 180.0
    ddh, ttg = arrival(PARABOLA, mc, 1000.0, [(10000.0, course)], wind_from, abs(head), 500.0, 1.0)[:2]
    assert ddh == pytest.approx(1000.0 - need, abs=0.05)
    assert ttg == pytest.approx(time_s, abs=0.05)  # DDH above zero: no climb added


def test_numbers_by_hand_for_the_notes():
    """The worked examples the pilot guide's reader can redo: 10 km, MC 0, 5 m/s of wind."""
    assert by_hand(0.0, 5.0, 10000.0)[2] == pytest.approx(316.6, abs=0.1)  # into the wind
    assert by_hand(0.0, -5.0, 10000.0)[2] == pytest.approx(196.2, abs=0.1)  # with it
    assert by_hand(1.0, 0.0, 10000.0)[2] == pytest.approx(264.0, abs=0.1)  # MC 1, still air


def test_ttg_adds_the_climb_still_needed_at_mc():
    _, _, need, time_s = by_hand(1.0, 0.0, 10000.0)
    ddh, ttg = arrival(PARABOLA, 1.0, 200.0, [(10000.0, 0.0)], None, 0.0, 500.0, 1.0)[:2]
    assert ddh == pytest.approx(200.0 - need, abs=0.05) and ddh < 0.0
    assert ttg == pytest.approx(time_s + (need - 200.0) / 1.0, abs=0.05)
    ddh, ttg = arrival(PARABOLA, 0.0, 200.0, [(10000.0, 0.0)], None, 0.0, 500.0, 1.0)[:2]
    assert ddh < 0.0 and ttg is None  # MC 0: no climb to count on, so no time to arrive in


def test_ttg_counts_the_climb_a_minimum_on_the_way_needs():
    legs = [(4000.0, 0.0), (6000.0, 0.0)]
    _, _, need1, _ = by_hand(1.0, 0.0, 4000.0)
    _, _, need, time_s = by_hand(1.0, 0.0, 10000.0)

    def fly(dh, spare, mc=1.0):
        return arrival(PARABOLA, mc, dh, legs, None, 0.0, 500.0, 1.0, [spare])

    short = fly(1000.0, -60.0)  # 60 m under the first point's minimum already, the target in reach
    assert short.ddh_m == pytest.approx(1000.0 - need, abs=0.05)  # the glide's, without climbing
    assert short.climb_m == pytest.approx(60.0 + need1, abs=0.05) and short.climb_leg == 0
    assert short.ttg_s == pytest.approx(time_s + 60.0 + need1, abs=0.05)
    assert short.spent_m == pytest.approx((need1, need), abs=0.05)
    both = fly(0.0, -60.0)  # the target needs more: the climb for it serves the first point too
    assert both.climb_leg == 1 and both.ttg_s == pytest.approx(time_s + need, abs=0.05)
    for spare in (need1 + 1.0, None):  # over the minimum, or a point without one
        free = fly(1000.0, spare)
        assert free.climb_m == 0.0 and free.climb_leg is None and free.ttg_s == pytest.approx(time_s, abs=0.05)
    assert fly(1000.0, -60.0, mc=0.0).ttg_s is None and fly(1000.0, -60.0, mc=0.0).ddh_m > 0.0
    unknown = fly(None, -60.0)  # a target with no elevation: the point on the way still counts
    assert unknown.ddh_m is None and unknown.ttg_s == pytest.approx(time_s + 60.0 + need1, abs=0.05)


def test_the_first_legs_speed_is_the_first_flown_legs():
    legs = [(0.0, 180.0), (8000.0, 0.0), (8000.0, 180.0)]  # over the point flown to, then into the wind
    into, _, _ = leg_speed(PARABOLA, 1.0, 5.0, 0.0, 500.0, 1.0)
    glide = arrival(PARABOLA, 1.0, 1000.0, legs, 0.0, 5.0, 500.0, 1.0)
    assert glide.ias_kmh == pytest.approx(into, abs=1e-6) and glide.spent_m[0] == 0.0


def test_legs_each_take_their_own_wind():
    """Out into a 5 m/s wind from the north and back with it: each leg by hand, summed."""
    legs = [(8000.0, 0.0), (8000.0, 180.0)]
    _, _, n1, t1 = by_hand(1.0, 5.0, 8000.0)
    _, _, n2, t2 = by_hand(1.0, -5.0, 8000.0)
    ddh, ttg = arrival(PARABOLA, 1.0, 1000.0, legs, 0.0, 5.0, 500.0, 1.0)[:2]
    assert ddh == pytest.approx(1000.0 - n1 - n2, abs=0.1)
    assert ttg == pytest.approx(t1 + t2, abs=0.1)


def test_a_crosswind_costs_against_a_search_over_every_speed():
    best = min(((0.5 + 0.01 * (u - 20) ** 2) / math.sqrt(u * u - 36.0), u)
               for u in (20.0 + i * 0.0005 for i in range(60001)))
    ias, ground, sink = leg_speed(PARABOLA, 0.0, 0.0, 6.0, 500.0, 1.0)
    assert ias / 3.6 == pytest.approx(best[1], abs=0.005)
    assert sink / ground == pytest.approx(best[0], rel=1e-6)
    assert ground < ias / 3.6  # crabbed


@pytest.mark.parametrize("polar", [ASK21_LAMINAR, ASG29_B21, ASG29_B21_NG])
@pytest.mark.parametrize("mc", [0.0, 1.0, 2.0, 3.0, 5.0])
def test_in_still_air_the_leg_speed_is_the_speed_to_fly(polar, mc):
    for mass, ratio in ((None, 1.0), (polar.mass_kg * 1.2, 1.15)):
        ias, ground, _ = leg_speed(polar, mc, 0.0, 0.0, mass, ratio)
        assert ias == pytest.approx(polar.speed_to_fly(mc, 0.0, mass, ratio), abs=0.05)
        assert ground == pytest.approx(ias / 3.6 * ratio, rel=1e-9)


def test_a_wind_too_strong_leaves_ddh_and_ttg_unknown():
    assert leg_speed(ASK21_LAMINAR, 1.0, 60.0, 0.0, 541.0, 1.0) is None
    assert arrival(ASK21_LAMINAR, 1.0, 500.0, [(5000.0, 90.0)], 90.0, 60.0, 541.0, 1.0)[:2] == (None, None)
    # Strong but not too strong: the fastest speed of the table, which still makes headway
    ias, ground, _ = leg_speed(ASK21_LAMINAR, 0.0, 45.0, 0.0, 541.0, 1.0)
    assert ias == pytest.approx(170.0, abs=0.1) and ground > 0.0


def test_no_polar_no_ddh_and_unknown_dh_only_ttg():
    assert arrival(None, 1.0, 500.0, [(5000.0, 0.0)], None, 0.0, 541.0, 1.0)[:2] == (None, None)
    ddh, ttg = arrival(ASK21_LAMINAR, 1.0, None, [(5000.0, 0.0)], None, 0.0, 541.0, 1.0)[:2]
    assert ddh is None and ttg > 0.0
    assert arrival(ASK21_LAMINAR, 1.0, 500.0, [], None, 0.0, 541.0, 1.0)[:2] == (None, None)


def test_the_ask21_by_its_table_in_still_air():
    """The real polar: at MC 0 about 110 km/h and 1.0 m/s, 10 km cost about 325 m (glide ratio 31)."""
    ddh, ttg = arrival(ASK21_LAMINAR, 0.0, 1000.0, [(10000.0, 0.0)], None, 0.0, 541.0, 1.0)[:2]
    ias, _, sink = leg_speed(ASK21_LAMINAR, 0.0, 0.0, 0.0, 541.0, 1.0)
    assert ddh == pytest.approx(1000.0 - 10000.0 * sink / (ias / 3.6), abs=0.01)
    assert 1000.0 - ddh == pytest.approx(10000.0 / 31.0, rel=0.03)
    assert ttg == pytest.approx(10000.0 / (ias / 3.6), abs=0.01)
