"""The polar and MacCready's speed to fly (nav/polar.py), and the HUD's speed command (vario.SpeedToFly)."""

import math

import pytest

from xp_gliding.adapter.vario import SpeedToFly
from xp_gliding.nav.polar import ASG29_B21, ASG29_B21_NG, ASK21_LAMINAR, Polar, fit_polynomial

POLARS = (ASK21_LAMINAR, ASG29_B21, ASG29_B21_NG)
VNE_KMH = ((ASK21_LAMINAR, 280.0), (ASG29_B21, 269.0), (ASG29_B21_NG, 269.0))


def level_sink(polar, ias_kmh):
    """The netto's sink in level flight at sea level and the table's mass."""
    return polar.sink(ias_kmh, ias_kmh / 3.6, 0.0, polar.mass_kg)


def best_by_search(polar, mc_ms, netto_ms=0.0, mass_kg=None, tas_per_ias=1.0):
    """The IAS that loses least height per metre on the way to a climb of mc_ms, by brute force over
    the fitted polar at this mass and height: MacCready's tangent without its closed form."""
    mass_kg = mass_kg or polar.mass_kg
    scale = math.sqrt(mass_kg / polar.mass_kg)
    best = None
    for k in range(int(polar.slowest_ms * 3.6 * 10), int(polar.fastest_ms * 3.6 * 10) + 1):
        ias = k / 10.0 * scale
        sink = polar.fitted_sink(ias / scale) * scale * tas_per_ias
        cost = (sink + mc_ms - netto_ms) / (ias / 3.6 * tas_per_ias)
        if best is None or cost < best[0]:
            best = (cost, ias)
    return best[1]


def test_the_fit_is_exact_on_a_cubic():
    points = [(u, 2e-5 * u ** 3 + 0.001 * u * u - 0.14 * u + 2.5) for u in (20.0, 25.0, 30.0, 40.0, 50.0)]
    assert fit_polynomial(points, 3) == pytest.approx((2.5, -0.14, 0.001, 2e-5))


@pytest.mark.parametrize("polar", POLARS)
def test_the_fitted_polar_stays_close_to_the_measured_points(polar):
    # From the least sink on: the speed to fly never asks for less.
    least = min(s for _, s in polar.table)
    first = max(k for k, (_, s) in enumerate(polar.table) if s == least)
    for v, s in polar.table[first:]:
        assert polar.fitted_sink(v) == pytest.approx(s, abs=0.02)


@pytest.mark.parametrize("polar", POLARS)
@pytest.mark.parametrize("mc", [0.0, 0.5, 1.0, 2.0, 3.0])
def test_the_speed_to_fly_is_the_tangent_from_the_setting(polar, mc):
    assert polar.speed_to_fly(mc) == pytest.approx(best_by_search(polar, mc), abs=0.3)


@pytest.mark.parametrize("polar", POLARS)
def test_more_maccready_or_sinking_air_is_faster(polar):
    speeds = [polar.speed_to_fly(mc) for mc in (0.0, 1.0, 2.0)]
    assert speeds == sorted(speeds) and speeds[0] < speeds[-1]
    # Air sinking at 1 m/s asks what a setting 1 m/s higher asks in still air.
    assert polar.speed_to_fly(1.0, netto_ms=-1.0) == pytest.approx(polar.speed_to_fly(2.0))


@pytest.mark.parametrize("polar", POLARS)
def test_the_speed_to_fly_stays_within_the_polar(polar):
    # Rising faster than the setting asks: the least sink. Sinking hard: the fastest measured speed.
    assert polar.speed_to_fly(1.0, netto_ms=3.0) == pytest.approx(polar.slowest_ms * 3.6)
    assert polar.speed_to_fly(5.0, netto_ms=-8.0) == pytest.approx(polar.fastest_ms * 3.6)


@pytest.mark.parametrize("polar, vne_kmh, heaviest_kg", [(ASK21_LAMINAR, 280.0, 600.0), (ASG29_B21, 269.0, 600.0),
                                                          (ASG29_B21_NG, 269.0, 600.0)])
def test_the_speed_to_fly_stays_under_the_never_exceed_speed_at_any_mass(polar, vne_kmh, heaviest_kg):
    assert polar.speed_to_fly(5.0, netto_ms=-8.0, mass_kg=heaviest_kg) < 0.85 * vne_kmh


def test_the_least_sink_is_never_slower_than_the_table():
    flat = Polar(((70.0, 1.0), (80.0, 1.0), (100.0, 1.2), (130.0, 2.0), (150.0, 2.9)), 400.0, 0.5, 90.0)
    assert flat.slowest_ms * 3.6 == pytest.approx(80.0)  # the last of the least sink
    assert flat.speed_to_fly(0.0, netto_ms=5.0) == pytest.approx(flat.slowest_ms * 3.6)


def test_ballast_makes_it_faster_by_the_square_root_of_the_mass():
    light = ASG29_B21.speed_to_fly(2.0)
    heavy = ASG29_B21.speed_to_fly(2.0, mass_kg=ASG29_B21.mass_kg * 1.21)
    assert heavy > light
    assert heavy == pytest.approx(best_by_search(ASG29_B21, 2.0, mass_kg=ASG29_B21.mass_kg * 1.21), abs=0.3)


def test_at_height_the_indicated_speed_to_fly_is_a_little_lower():
    low = ASK21_LAMINAR.speed_to_fly(2.0)
    high = ASK21_LAMINAR.speed_to_fly(2.0, tas_per_ias=1.3)
    assert high < low
    assert high == pytest.approx(best_by_search(ASK21_LAMINAR, 2.0, tas_per_ias=1.3), abs=0.3)


# --- the netto's sink, within the table and above it ----------------------------------------------------

@pytest.mark.parametrize("polar", POLARS)
def test_within_the_table_the_sink_is_straight_lines_between_the_measured_points(polar):
    for (v0, s0), (v1, s1) in zip(polar.table, polar.table[1:]):
        assert level_sink(polar, v0) == pytest.approx(s0)
        assert level_sink(polar, 0.75 * v0 + 0.25 * v1) == pytest.approx(0.75 * s0 + 0.25 * s1)
        assert level_sink(polar, v1) == pytest.approx(s1)


@pytest.mark.parametrize("polar", POLARS)
def test_the_sink_has_no_step_where_the_table_ends(polar):
    last, sink = polar.table[-1]
    assert level_sink(polar, last + 1e-6) == pytest.approx(sink, abs=1e-6)


@pytest.mark.parametrize("polar, vne_kmh", VNE_KMH)
def test_above_the_table_the_sink_keeps_growing_up_to_the_never_exceed_speed(polar, vne_kmh):
    last, sink = polar.table[-1]
    before = sink
    for v in range(int(last) + 1, int(vne_kmh) + 1):
        now = level_sink(polar, v)
        assert before < now < before + 0.2  # and no step on the way
        before = now
    assert before == pytest.approx(sink * (vne_kmh / last) ** 3, rel=0.02)  # the same drag coefficient


@pytest.mark.parametrize("ias_kmh, sink", [(175.0, 2.95), (180.0, 3.23), (190.0, 3.85), (200.0, 4.52), (215.0, 5.70),
                                           (230.0, 7.07)])
def test_above_the_table_the_ask21_sinks_as_it_did_in_dives(ias_kmh, sink):
    # The mean of three dives in calm air, X-Plane 12.4.4, 2026-12-25.
    assert level_sink(ASK21_LAMINAR, ias_kmh) == pytest.approx(sink, abs=0.15)


# --- the HUD's speed command ------------------------------------------------------------------------

def cruise(stf, seconds, netto, ias, mc=1.0, circling=0, polar=ASK21_LAMINAR, t0=0.0):
    t = t0
    for k in range(int(seconds * 10)):
        t = t0 + k * 0.1
        stf.update(t, polar, mc, netto, ias, ias / 3.6, 541.0, circling)
    return t


def test_the_speed_command_says_faster_or_slower_and_nothing_on_speed():
    stf = SpeedToFly()
    target = ASK21_LAMINAR.speed_to_fly(1.0)
    cruise(stf, 5.0, 0.0, target)
    assert stf.valid and stf.kmh == pytest.approx(target) and stf.command == 0
    cruise(stf, 1.0, 0.0, target - 10.0)
    assert stf.command == 1  # a little faster
    cruise(stf, 1.0, 0.0, target - 30.0)
    assert stf.command == 2
    cruise(stf, 1.0, 0.0, target + 30.0)
    assert stf.command == -2


def test_the_speed_command_follows_the_netto_smoothed():
    stf = SpeedToFly()
    t = cruise(stf, 10.0, 0.0, 110.0)
    still = stf.kmh
    stf.update(t + 0.1, ASK21_LAMINAR, 1.0, -3.0, 110.0, 110.0 / 3.6, 541.0, 0)
    assert still < stf.kmh < ASK21_LAMINAR.speed_to_fly(1.0, -3.0) - 5.0  # it moves, not at once
    cruise(stf, 15.0, -3.0, 110.0, t0=t + 0.2)
    assert stf.kmh == pytest.approx(ASK21_LAMINAR.speed_to_fly(1.0, -3.0), abs=0.5)


def test_no_speed_command_while_circling_or_without_a_polar():
    stf = SpeedToFly()
    cruise(stf, 3.0, 0.0, 90.0, circling=1)
    assert not stf.valid and stf.command == 0
    cruise(stf, 3.0, 0.0, 90.0, polar=None)
    assert not stf.valid and stf.command == 0
