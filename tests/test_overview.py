"""The thermals on the view from above (`engine/overview.py`)."""

import math

import pytest

from xp_gliding.engine import overview
from xp_gliding.engine.field import FieldConfig, ThermalField
from xp_gliding.engine.geo import LocalFrame
from xp_gliding.engine.markers import strength_class
from xp_gliding.engine.wind import AirDrift

TOBALABA = (-33.4558, -70.5469)
T = 45000.0  # 16:30 UTC, early afternoon at Tobalaba
WSTAR = 3.0
ZI = 1800.0


def field_here(range_m=6000.0):
    lat, lon = TOBALABA
    field = ThermalField(FieldConfig(seed=1, day=180, zi_m=ZI, range_m=range_m), LocalFrame(lat, lon))
    field.update(T, lat, lon)
    return field


def test_pixels_per_metre_follow_the_field_of_view_and_the_depth():
    assert overview.px_per_m(2000.0, 90.0, 1000.0) == pytest.approx(1.0)  # tan 45 = 1
    assert overview.px_per_m(2000.0, 90.0, 20000.0) == pytest.approx(0.05)
    assert overview.px_per_m(2560.0, 60.0, 20000.0) == pytest.approx(1280.0 / math.tan(math.radians(30.0)) / 20000.0)
    for bad in ((0.0, 60.0, 1000.0), (2000.0, 0.0, 1000.0), (2000.0, 180.0, 1000.0), (2000.0, 60.0, 0.0),
                (2000.0, 60.0, -5.0), (2000.0, float("nan"), 1000.0)):
        assert overview.px_per_m(*bad) is None


def test_the_screen_top_is_the_heading():
    # Heading north: east is right, north is up.
    assert overview.screen_offset(100.0, 0.0, 0.0, 2.0) == pytest.approx((200.0, 0.0))
    assert overview.screen_offset(0.0, 100.0, 0.0, 2.0) == pytest.approx((0.0, 200.0))
    # Heading east: east is up, north is to the left, south to the right.
    assert overview.screen_offset(100.0, 0.0, 90.0, 1.0) == pytest.approx((0.0, 100.0))
    assert overview.screen_offset(0.0, 100.0, 90.0, 1.0) == pytest.approx((-100.0, 0.0))
    # Heading south-west: north-east is straight down.
    x, y = overview.screen_offset(100.0, 100.0, 225.0, 1.0)
    assert x == pytest.approx(0.0, abs=1e-9) and y == pytest.approx(-100.0 * math.sqrt(2.0))


def test_a_circle_is_wound_clockwise_round_its_centre():
    points = overview.circle(10.0, -5.0, 7.0, 24)
    assert len(points) == 24
    assert all(math.hypot(x - 10.0, y + 5.0) == pytest.approx(7.0) for x, y in points)
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]))
    assert area < 0.0  # clockwise, y up: what Panel Graphics fills


def test_the_marks_are_the_climbable_thermals_within_the_fields_range_where_they_are():
    field = field_here()
    lat, lon = TOBALABA
    marks = overview.choose(field, field.frame, AirDrift(), lat, lon, 1700.0, T, WSTAR, ZI)
    assert 0 < len(marks) <= overview.MAX_MARKS
    assert not any(m.spot for m in marks)
    for m in marks:
        assert math.hypot(m.de_m, m.dn_m) <= 6000.0 + 1.0
        assert 0 < m.r1_m < 500.0 and m.strength >= strength_class(1.5)
    # Each is where its thermal is over the ground, from the glider.
    here = LocalFrame(lat, lon)
    alive = {(round(th.lat, 9), round(th.lon, 9)) for th in field.alive(T)}
    for m in marks[:20]:
        mlat, mlon = here.to_latlon(m.de_m, m.dn_m)
        assert (round(mlat, 9), round(mlon, 9)) in alive


def test_the_marks_say_which_thermals_a_cloud_spot_fired():
    field = field_here()
    lat, lon = TOBALABA
    every_other = {id(th) for i, th in enumerate(field.thermals()) if i % 2}
    marks = overview.choose(field, field.frame, AirDrift(), lat, lon, 1700.0, T, WSTAR, ZI,
                            lambda th: id(th) in every_other)
    assert any(m.spot for m in marks) and not all(m.spot for m in marks)


def test_in_wind_a_mark_is_where_its_thermal_has_drifted_to():
    field = field_here()
    lat, lon = TOBALABA
    drift = AirDrift()
    drift.dlat_deg, drift.dlon_deg = 0.0, 1000.0 / (111320.0 * math.cos(math.radians(lat)))  # 1 km east
    marks = overview.choose(field, field.frame, drift, lat, lon, 1700.0, T, WSTAR, ZI)
    assert marks, "the glider is in the air's frame too: thermals stay around it"
    here = LocalFrame(lat, lon)
    drifted = {tuple(round(v, 1) for v in here.to_enu(*drift.to_ground(th.lat, th.lon))) for th in field.alive(T)}
    assert all((round(m.de_m, 1), round(m.dn_m, 1)) in drifted for m in marks)
    # They are chosen around the glider's place in the air: within the range of it, over the ground.
    assert all(math.hypot(m.de_m, m.dn_m) <= 6000.0 + 1.0 for m in marks)


def test_the_marks_are_read_halfway_up_whatever_the_glider_s_height():
    field = field_here()
    lat, lon = TOBALABA
    marks = overview.choose(field, field.frame, AirDrift(), lat, lon, 1700.0, T, WSTAR, ZI)
    from xp_gliding.engine.markers import MarkerParams, select_markers
    e, n = field.frame.to_enu(lat, lon)
    p = MarkerParams(range_m=6000.0, keep_range_m=6000.0, max_count=overview.MAX_MARKS)
    assert len(marks) == len(select_markers(field, e, n, 850.0, T, WSTAR, ZI, params=p))


def test_each_thermal_is_read_halfway_up_its_own_layer_over_any_ground():
    # Gemini's audit, 2026-12-03: read over the glider's ground, thermals whose floor was 784 m
    # lower were read above their cloud base, and none was drawn.
    field = field_here()
    lat, lon = TOBALABA
    flat = overview.choose(field, field.frame, AirDrift(), lat, lon, 1700.0, T, WSTAR, ZI)
    for th in field.thermals():
        th.floor_m = 1116.0
    floored = overview.choose(field, field.frame, AirDrift(), lat, lon, 1700.0, T, WSTAR, ZI)
    assert flat and [(m.de_m, m.dn_m, m.strength) for m in floored] == [(m.de_m, m.dn_m, m.strength) for m in flat]


def test_without_a_field_there_is_nothing_to_mark():
    assert overview.choose(None, None, AirDrift(), *TOBALABA, 1700.0, T, WSTAR, ZI) == []


def test_the_typical_core_is_the_median_of_the_thermals_met_and_weaker_than_the_plans():
    from xp_gliding.engine import updraft
    from xp_gliding.engine.markers import MarkerParams, select_markers
    field = field_here()
    lat, lon = TOBALABA
    top = 1350.0
    core = overview.typical_core(field, field.frame, AirDrift(), lat, lon, top, T, WSTAR, ZI)
    e, n = field.frame.to_enu(lat, lon)
    params = MarkerParams(range_m=6000.0, keep_range_m=6000.0, min_core_ms=0.0, max_count=1 << 30)
    cores = sorted(m.core_ms for m in select_markers(field, e, n, overview.SHARE * top, T, WSTAR, ZI, params=params))
    assert len(cores) > 10
    assert core == pytest.approx(cores[len(cores) // 2] if len(cores) % 2 else
                                 0.5 * (cores[len(cores) // 2 - 1] + cores[len(cores) // 2]))
    # A mature thermal of median strength with no sink around it, what the plan said: stronger.
    assert core < updraft.updraft_velocity(0.0, overview.SHARE * top, ZI, WSTAR)
    # Only those a cloud spot fired, with a map; none without a field or a thermal.
    some = {id(m.thermal) for m in select_markers(field, e, n, overview.SHARE * top, T, WSTAR, ZI, params=params)[:3]}
    assert overview.typical_core(field, field.frame, AirDrift(), lat, lon, top, T, WSTAR, ZI,
                                 lambda th: id(th) in some) is not None
    assert overview.typical_core(field, field.frame, AirDrift(), lat, lon, top, T, WSTAR, ZI, lambda th: False) is None
    assert overview.typical_core(None, field.frame, AirDrift(), lat, lon, top, T, WSTAR, ZI) is None


def test_the_waves_band_marks_are_where_the_markers_put_them_from_the_glider():
    from xp_gliding.engine import wave as wv
    model = wv.Wave(wv.SIERRA_BISHOP)
    model.set_wind(15.0, 5.0)
    assert overview.wave_bands(model, 37.3, -118.5, 4500.0, 0.0) == []
    mid, x = 0.5 * model.length_m, model.band_x(0)
    lat, lon = model.frame.to_latlon(mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)
    bands = overview.wave_bands(model, lat, lon, 4500.0, 3.0)
    marks = model.band_marks(mid, 4500.0, 3.0, x)
    assert len(bands) == len(marks) >= 9
    here = LocalFrame(lat, lon)
    for b, (_, me, mn, w) in zip(bands, marks):
        de, dn = here.to_enu(*model.frame.to_latlon(me, mn))
        assert (b.de_m, b.dn_m) == pytest.approx((de, dn), abs=0.01)
        assert b.strength == strength_class(w)
    # one in the glider's band, within half a step along it
    assert min(math.hypot(b.de_m, b.dn_m) for b in bands) <= 0.5 * wv.BAND_MARK_STEP_M + 1.0
    assert overview.diamond(0.0, 0.0, 2.0) == [(0.0, 2.0), (2.0, 0.0), (0.0, -2.0), (-2.0, 0.0)]
