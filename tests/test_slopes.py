"""Sunny slopes (`engine/slopes.py`): the ground's sources, their thermals, and what the field gives up."""
import math
import random

import pytest

from xp_gliding.engine import field as f, slopes as sl, streets as sr, sun
from xp_gliding.engine.clouds import CloudCatalog
from xp_gliding.engine.geo import LocalFrame, radii_of_curvature
from xp_gliding.engine.wind import AirDrift

LAT, LON, DAY = -33.4, -70.4, 355
MORNING, NOON, EVENING = 13 * 3600.0, 16.7 * 3600.0, 21 * 3600.0  # UTC: 10:00, about 13:40 and 18:00 there
WIDE = f.SKIES["wide_carriers"]
ZI, WSTAR = 2000.0, 3.0


def ridges(lat, lon, face_m=3000.0, height_m=1000.0):
    """Crests north to south: faces of face_m that look east and west by turns, about 18 degrees steep."""
    e = math.radians(lon - LON) * radii_of_curvature(LAT)[1] * math.cos(math.radians(LAT))
    x = (e / face_m) % 2.0
    return 800.0 + height_m * (x if x < 1.0 else 2.0 - x)


def flat(lat, lon):
    return 800.0


def ground_of(height, lat=LAT, lon=LON, reach_m=16000.0, order=None, wet=lambda lat, lon: False):
    ground = sl.Ground()
    points = [p for tile in sl.SunnySlopes.tiles_near(lat, lon, reach_m) for p in ground.missing(*tile)]
    points = sorted(set(points))
    if order is not None:
        random.Random(order).shuffle(points)
    for a, b in points:
        at = ground.place(a, b)
        ground.put(a, b, height(*at), wet(*at))
    return ground


GROUNDS = {}


def hills():
    """The ridges' ground, made once: it does not change."""
    if "hills" not in GROUNDS:
        GROUNDS["hills"] = ground_of(ridges)
    return GROUNDS["hills"]


def config_of(slopes, seed=1, streets=None, range_m=8000.0, **kw):
    return f.FieldConfig(seed=seed, day=DAY, sky=WIDE, range_m=range_m, sun_min_deg=10.0, streets=streets,
                         slopes=slopes, **kw)


def make(slopes, t=MORNING, seed=1, streets=None, frame=None, accept=None, lat=LAT, lon=LON, **kw):
    field = f.ThermalField(config_of(slopes, seed, streets, **kw), frame or LocalFrame(lat, lon), accept)
    field.update(t, lat, lon)
    field.build_some(math.inf)
    return field


def steady(speed_ms, t=MORNING):
    """A track of the air in this wind from the west, on the ground at t."""
    drift = AirDrift()
    drift.advance(speed_ms, 0.0, LAT, t)
    track = sl.Track()
    track.note(t, drift, LAT)
    return track


def numbers(th):
    return th.lat, th.lon, th.birth, th.death, th.wgain, th.rgain, th.gain, th.stretch, th.depth


def as_set(thermals):
    return {numbers(th) for th in thermals}


def alive(field, t):
    return as_set(field.alive(t))


def of_sources(field):
    return [th for key, thermals in field._tiles.items() if key[0] == f.SLOPE_KEY for th in thermals]


# --- off, and over flat ground -------------------------------------------------------------------


@pytest.mark.parametrize("streets_kt", [0.0, 20.0])
def test_flat_ground_is_the_sky_without_them_to_the_last_bit(streets_kt):
    def streets():
        s = sr.Streets(1, DAY)
        s.consider(MORNING, [0.0, 4000.0], [streets_kt * sr.KT_MS] * 2, [0.0, 0.0], 1500.0, 5600.0, LAT)
        return s
    plain = make(None, streets=streets())
    level = make(sl.SunnySlopes(1, DAY, ground_of(flat)), streets=streets())
    assert as_set(level.thermals()) == as_set(plain.thermals())
    for k in range(300):
        at = ((k * 733) % 9973 - 5000.0, (k * 1291) % 9967 - 5000.0, 100.0 + 6.0 * k, MORNING, WSTAR, ZI)
        assert level.lift_at(*at) == plain.lift_at(*at)


def test_none_with_the_sun_too_high_nor_with_it_down():
    slopes = sl.SunnySlopes(1, DAY, hills())
    noon = [slopes.shares(config_of(slopes), *tile, NOON)[0] for tile in slopes.tiles_near(LAT, LON, 5000.0)]
    assert max(noon) < 0.05
    night = [slopes.shares(config_of(slopes), *tile, 5 * 3600.0)[0] for tile in slopes.tiles_near(LAT, LON, 5000.0)]
    assert max(night) == 0.0


# --- the ground ----------------------------------------------------------------------------------


def test_the_suns_direction_agrees_with_its_elevation():
    for lat, lon, t in ((LAT, LON, MORNING), (47.0, 8.0, 40000.0), (0.0, 179.9, 3000.0), (69.0, 19.0, 0.0)):
        e, n, u = sun.direction(lat, lon, DAY, t)
        assert e * e + n * n + u * u == pytest.approx(1.0)
        assert math.degrees(math.asin(u)) == pytest.approx(sun.sun_elevation_deg(lat, lon, DAY, t), abs=1e-6)
    assert sun.direction(LAT, LON, DAY, MORNING)[0] > 0.7  # east in the morning
    assert sun.direction(LAT, LON, DAY, EVENING)[0] < -0.7


def test_sources_are_on_the_faces_and_look_the_right_way():
    found = [s for tile in sl.SunnySlopes.tiles_near(LAT, LON, 8000.0) for s in hills().sources(*tile)]
    assert {s.key[2] for s in found} == {1, 3}  # these ridges face east and west only
    for s in found:
        here, east = ridges(s.lat, s.lon), ridges(s.lat, s.lon + 0.001)
        assert (east < here) == (s.key[2] == 1)
        assert (s.normal[0] > 0.0) == (s.key[2] == 1)
        assert sum(c * c for c in s.normal) == pytest.approx(1.0)


def test_a_tile_waits_for_all_its_ground():
    ground = sl.Ground()
    points = ground.missing(5, 7)
    assert len(points) == (sl.SIDE + 2) ** 2
    for a, b in points[:-1]:
        ground.put(a, b, 100.0 * a)
        assert ground.sources(5, 7) is None
    ground.put(*points[-1], 100.0 * points[-1][0])
    assert len(ground.sources(5, 7)) == 1 and ground.missing(5, 7) == []


def test_no_source_on_water_nor_on_a_gentle_slope_nor_where_there_is_no_ground():
    near = sl.SunnySlopes.tiles_near(LAT, LON, 3000.0)
    for ground in (ground_of(ridges, reach_m=3000.0, wet=lambda lat, lon: True),
                   ground_of(lambda lat, lon: ridges(lat, lon, height_m=300.0), reach_m=3000.0),
                   ground_of(lambda lat, lon: None, reach_m=3000.0),
                   ground_of(lambda lat, lon: math.nan, reach_m=3000.0)):
        assert all(ground.sources(*tile) == () for tile in near)


def test_the_ground_is_one_across_the_antimeridian():
    ground = sl.Ground()
    assert sl.tile_of(10.0, 179.999) == (500, 8999) and sl.tile_of(10.0, -180.0) == (500, -9000)
    assert set(ground.points_of(500, 8999)) & set(ground.points_of(500, -9000))
    assert (500, -9000) in sl.SunnySlopes.tiles_near(10.0, 179.999, 5000.0)


def test_the_ground_wanted_is_read_a_few_points_a_frame():
    ground, asked = sl.Ground(), []
    tiles = sl.SunnySlopes.tiles_near(LAT, LON, 4000.0)
    assert not ground.due(0.0)
    assert all(ground.sources(*tile) is None for tile in tiles) and list(ground.wanted) == tiles
    frames = 0
    while ground.due(0.0):
        n = ground.read(lambda lat, lon: (asked.append((lat, lon)), (ridges(lat, lon), False))[1], 40, 0.0)
        assert 0 < n < 40 + (sl.SIDE + 2) ** 2
        frames += 1
    assert frames > 3 and len(set(asked)) == len(asked)
    assert [[s.key for s in ground.sources(*tile)] for tile in tiles] == [
        [s.key for s in hills().sources(*tile)] for tile in tiles]
    assert not ground.wanted and not ground.given_up


def test_ground_that_does_not_answer_is_asked_again_and_then_is_flat():
    ground = sl.Ground()
    assert ground.sources(5, 7) is None
    ground.read(lambda lat, lon: (None, False), 40, 100.0)
    assert not ground.due(100.5) and ground.due(100.0 + sl.RETRY_S)
    ground.read(lambda lat, lon: (None, False), 40, 100.0 + sl.RETRY_S)
    assert ground.sources(5, 7) is None and ground.given_up == 0
    late = sl.Ground()
    late.sources(5, 7)
    late.read(lambda lat, lon: (None, False), 40, 100.0)
    late.read(lambda lat, lon: (50000.0 * lat, False), 40, 105.0)  # it did answer
    assert len(late.sources(5, 7)) == 1 and not late.wanted and not late.due(1e9)
    ground.read(lambda lat, lon: (None, False), 40, 100.0 + sl.GIVE_UP_S)
    assert ground.sources(5, 7) == () and ground.given_up == (sl.SIDE + 2) ** 2 and not ground.due(1e9)


# --- how much ------------------------------------------------------------------------------------


def test_ground_a_neighbours_reading_answered_for_is_not_waited_for():
    """Two tiles share the points at their edge. One that did not answer for the first tile and did for
    the second left the first in the list of the late: always due, so no other work got a frame."""
    ground = sl.Ground()
    assert ground.sources(0, 0) is None
    shared = ground.place(0, sl.SIDE)
    ground.read(lambda lat, lon: (None if (lat, lon) == shared else 100.0, False), 40, 0.0)
    assert ground.missing(0, 0) == [(0, sl.SIDE)] and ground.sources(0, 1) is None
    ground.read(lambda lat, lon: (100.0, False), 40, 0.1)
    assert ground.sources(0, 0) == () == ground.sources(0, 1)
    assert not ground.wanted and not ground.due(1e9)
    assert ground.sources(0, 2) is None and ground.due(0.2)  # and the next is read at once


@pytest.mark.parametrize("t, facing", [(MORNING, 1), (EVENING, 3)])
def test_the_slope_in_the_sun_works_and_the_other_rests(t, facing):
    slopes = sl.SunnySlopes(1, DAY, hills())
    config = config_of(slopes)
    some = 0
    for tile in slopes.tiles_near(LAT, LON, 6000.0):
        share, duties = slopes.shares(config, *tile, t)
        for source, duty in zip(hills().sources(*tile), duties):
            assert (duty > 0.0) == (source.key[2] == facing)
        assert 0.0 <= share <= sl.SHARE_MAX + 1e-9
        some += share > 0.0
    assert some > 10


def test_lives_shorten_in_wind_so_none_drifts_far():
    for life in (720.0, 900.0, 1199.0, 1500.0, 1800.0):
        assert sl.parts(life, 0.0) == sl.parts(life, 1.0) == sl.parts(life, math.nan) == 1
        for speed in (1.5, 2.0, 3.0, 4.4):
            assert sl.LIFE_MIN_S <= life / sl.parts(life, speed) <= sl.DRIFT_MAX_M / speed + 1e-6
        for speed in (12.0, math.inf):
            assert sl.LIFE_MIN_S <= life / sl.parts(life, speed) <= 1.5 * sl.LIFE_MIN_S


def test_the_wind_shortens_the_lives_and_does_not_move_the_turns():
    """The births of a morning do not add up small differences of the wind since dawn."""
    def births(speed):
        slopes = sl.SunnySlopes(1, DAY, hills(), steady(speed))
        config, found = config_of(slopes), set()
        for tile in slopes.tiles_near(LAT, LON, 6000.0):
            for source in hills().sources(*tile):
                slopes.number_at(config, source, MORNING)
                cycle = next(c for key, c in slopes._cycles.items() if key[0] == source.key)
                found |= {(source.key, round(b, 3), round(e, 3)) for b, e in zip(cycle.births, cycle.ends)}
        return found
    calm, light, same, strong = (births(v) for v in (0.0, 2.0, 2.06, 5.0))
    assert len(light & same) > 0.95 * len(light)  # one turn in some tens is split in another number
    begin = [{b[:2] for b in some} for some in (calm, light, strong)]
    assert begin[0] <= begin[1] and begin[0] <= begin[2] and len(begin[2]) > 2 * len(begin[0])


def test_nor_does_the_wind_choose_which_rise_how_strong_and_from_where():
    """A thermal is drawn by its turn: drawn by its number in the day, one earlier turn split in
    another number made another thermal of each one after it."""
    def risen(speed):
        slopes = sl.SunnySlopes(1, DAY, hills(), steady(speed))
        return {(round(th.birth, 3), round(th.wgain, 9), round(th.rgain, 9),
                 *(round(x, 7) for x in slopes.track.to_ground(th.lat, th.lon, th.birth)))
                for th in of_sources(make(slopes))}
    a, b = risen(2.0), risen(2.1)
    assert len(a) > 15 and len(a & b) > 0.8 * max(len(a), len(b))


@pytest.mark.parametrize("speed", [0.0, 5.0])
def test_the_lift_given_up_is_the_lift_brought(speed):
    """Air lifted by all the thermals alive, in units of a mean one, over the same places."""
    def lifted(slopes, seed):
        config = config_of(slopes, seed)
        field = f.ThermalField(config, LocalFrame(LAT, LON))
        field.update(MORNING, LAT, LON)
        return sum(th.wgain * th.gain * (th.rgain * th.stretch) ** 2 * f.envelope_flux(
            (MORNING - th.birth) / (th.death - th.birth))
            for th in field.alive(MORNING) if max(abs(th.e), abs(th.n)) < 9000.0), len(of_sources(field))
    before = after = sources = 0
    for seed in range(60):
        before += lifted(None, seed)[0]
        one, count = lifted(sl.SunnySlopes(seed, DAY, hills(), steady(speed)), seed)
        after += one
        sources += count
    assert sources > 60 * 20
    assert after == pytest.approx(before, rel=0.05)


def test_the_streets_take_over_as_they_grow():
    def share(strength):
        streets = sr.Streets(1, DAY, sr.Plan(strength, 90.0, 5600.0, lat_ref=-35.0))
        slopes = sl.SunnySlopes(1, DAY, hills())
        config = config_of(slopes, streets=streets)
        return sum(slopes.shares(config, *tile, MORNING)[0] for tile in slopes.tiles_near(LAT, LON, 6000.0))
    assert share(0.0) > share(0.5) > share(0.9) > share(1.0) == 0.0


def test_in_full_streets_the_sky_is_the_streets_own():
    def streets():
        return sr.Streets(1, DAY, sr.Plan(1.0, 90.0, 5600.0, lat_ref=-35.0))
    with_slopes = make(sl.SunnySlopes(1, DAY, hills(), steady(10.0)), streets=streets())
    assert as_set(with_slopes.thermals()) == as_set(make(None, streets=streets()).thermals())


# --- the thermals --------------------------------------------------------------------------------


@pytest.mark.parametrize("speed", [0.0, 5.0])
def test_they_are_born_at_their_sources_and_drift_with_the_air(speed):
    slopes = sl.SunnySlopes(1, DAY, hills(), steady(speed))
    field = make(slopes)
    born = of_sources(field)
    assert len(born) > 15
    places = [s for tile in slopes.tiles_near(LAT, LON, 20000.0) for s in hills().sources(*tile) or ()]
    frame = LocalFrame(LAT, LON)
    for th in born:
        assert th.birth <= MORNING < th.death
        at = frame.to_enu(*slopes.track.to_ground(th.lat, th.lon, th.birth))
        assert min(math.dist(at, frame.to_enu(s.lat, s.lon)) for s in places if s.key[2] == 1) < sl.RADIUS_M + 5.0
        assert (th.death - th.birth) * speed <= max(sl.DRIFT_MAX_M, 1.5 * sl.LIFE_MIN_S * speed) + 1.0


def test_a_source_sends_one_at_a_time_and_from_the_same_place_all_day():
    slopes = sl.SunnySlopes(1, DAY, hills())
    config = config_of(slopes)
    east = [s for tile in slopes.tiles_near(LAT, LON, 3000.0) for s in hills().sources(*tile) if s.key[2] == 1]
    total = 0
    for source in east:
        seen, last = [], None
        for k in range(240):
            number = slopes.number_at(config, source, MORNING + 30.0 * k)
            if number is not None and number != last:
                last = number
                th = slopes.thermal(config, source, number)
                if th is not None:
                    assert not seen or th.birth >= seen[-1].death
                    seen.append(th)
        assert len({(th.lat, th.lon) for th in seen}) == len(seen)
        total += len(seen)
    assert len(east) > 5 and total > 2 * len(east)


def test_the_order_the_ground_comes_in_does_not_change_the_sky():
    skies = [alive(make(sl.SunnySlopes(1, DAY, ground_of(ridges, order=order), steady(3.0))), MORNING)
             for order in (None, 1, 2)]
    assert skies[0] == skies[1] == skies[2]


def test_nothing_is_settled_over_ground_not_read_yet_and_then_all_of_it_is():
    whole = make(sl.SunnySlopes(1, DAY, hills(), steady(3.0)))
    assert whole.slopes_waiting(MORNING) == 0
    slopes = sl.SunnySlopes(1, DAY, sl.Ground(), steady(3.0))
    field = make(slopes)
    assert field.slopes_waiting(MORNING) > 0 and not of_sources(field)
    for (a, b), (height, wet) in hills()._points.items():
        slopes.ground.put(a, b, height, wet)
    field.update(MORNING, LAT, LON)
    assert field.slopes_waiting(MORNING) == 0
    assert alive(field, MORNING) == alive(whole, MORNING)


def test_a_field_loaded_a_little_a_frame_is_the_same_and_leaves_little_for_the_last():
    whole = make(sl.SunnySlopes(1, DAY, hills(), steady(3.0)))
    field = f.ThermalField(config_of(sl.SunnySlopes(1, DAY, hills(), steady(3.0))), LocalFrame(LAT, LON))
    field.queue_build(MORNING, LAT, LON)
    steps = 0
    while not field.build_some(0.0):
        steps += 1
    assert steps > 200
    up = {key: number[:2] for key, number in field._sources_up.items()}
    assert len(up) > 100 and up == {key: number[:2] for key, number in whole._sources_up.items()}
    field.update(MORNING, LAT, LON)
    assert alive(field, MORNING) == alive(whole, MORNING)


def windy_flight(slopes, fields, seconds, step=1.0):
    """Fly fields of one sky in a wind that turns and grows, noting the air as the adapter would."""
    drift, t = AirDrift(), MORNING
    for k in range(int(seconds / step) + 1):
        t = MORNING + k * step
        drift.advance(2.0 + 3.0 * math.sin(k / 400.0), 1.5 * math.cos(k / 700.0), LAT, t)
        slopes.track.note(t, drift, LAT)
        for field in fields:
            field.update(t, LAT, LON)
            field.build_some(0.001)
        yield t


def test_nothing_alive_moves_or_goes_before_its_time_when_the_wind_changes():
    slopes = sl.SunnySlopes(1, DAY, hills())
    slopes.track.note(MORNING, AirDrift(), LAT)
    field = make(slopes)
    before = {}
    for t in windy_flight(slopes, [field], 2400.0, step=2.0):
        now = {id(th): (th, numbers(th)) for th in field.alive(t)}
        for key, (th, as_it_was) in before.items():
            if th.death > t and math.hypot(th.e, th.n) < 5000.0:
                assert now.get(key, (None, None))[1] == as_it_was or t - th.birth < 5.0
        before = now


def test_a_field_made_later_or_from_elsewhere_has_the_same_thermals():
    """Reloading, or another local origin: births are where the air was then, not where today's
    wind would have it."""
    slopes = sl.SunnySlopes(1, DAY, hills())
    slopes.track.note(MORNING, AirDrift(), LAT)
    field = make(slopes)
    for t in windy_flight(slopes, [field], 2400.0, step=2.0):
        pass
    again = make(slopes, t=t, frame=LocalFrame(LAT + 0.3, LON - 0.2))

    def near(sky):
        frame = LocalFrame(LAT, LON)
        return {numbers(th) for th in sky.alive(t) if math.hypot(*frame.to_enu(th.lat, th.lon)) < 6000.0}
    assert len(near(field)) > 20
    assert near(again) == near(field)
    again.set_frame(LocalFrame(LAT, LON))
    for k in range(100):
        at = ((k * 733) % 6000 - 3000.0, (k * 1291) % 6000 - 3000.0, 700.0, t, WSTAR, ZI)
        assert again.lift_at(*at) == pytest.approx(field.lift_at(*at), abs=1e-9)


def test_the_lift_has_no_steps_as_thermals_come_and_go():
    slopes = sl.SunnySlopes(1, DAY, hills())
    slopes.track.note(MORNING, AirDrift(), LAT)
    field = make(slopes)
    points = [((k * 733) % 6000 - 3000.0, (k * 1291) % 6000 - 3000.0) for k in range(40)]
    last, worst = None, 0.0
    for t in windy_flight(slopes, [field], 900.0):
        now = [field.lift_at(e, n, 700.0, t, WSTAR, ZI) for e, n in points]
        if last is not None:
            worst = max(worst, max(abs(a - b) for a, b in zip(now, last)))
        last = now
    assert worst < 0.15  # in a second


def test_water_keeps_theirs_away_too():
    whole = make(sl.SunnySlopes(1, DAY, hills()))
    field = make(sl.SunnySlopes(1, DAY, hills(), is_wet=lambda lat, lon: lon < LON))
    kept = of_sources(field)
    assert kept and all(th.lon >= LON for th in kept)
    assert as_set(kept) == {numbers(th) for th in of_sources(whole) if th.lon >= LON}


# --- where they do not go ------------------------------------------------------------------------


def test_a_sky_with_slopes_shows_no_clouds():
    catalog = CloudCatalog(config_of(sl.SunnySlopes(1, DAY, hills())), LocalFrame(LAT, LON))
    for _ in range(50):
        assert not catalog.update(MORNING, LAT, LON)
    assert not list(catalog.thermals())


def test_not_with_areas_nor_without_the_sun():
    slopes = sl.SunnySlopes(1, DAY, hills())
    with pytest.raises(ValueError):
        config_of(slopes, areas=True)
    dark = f.FieldConfig(seed=1, day=DAY, sky=WIDE, range_m=5000.0, slopes=slopes)
    assert f.ThermalField(dark, LocalFrame(LAT, LON)).slopes is None


# --- the clock moved by hand, less than makes another sky (Neon's audit, 2026-12-23) -------------

def test_the_track_outlasts_every_step_of_the_clock_that_keeps_the_sky():
    from xp_gliding.adapter.clouds import JUMP_S
    assert sl.GAP_S > JUMP_S


@pytest.mark.parametrize("step", [-119.0, -60.0, -1.0, 61.0, 90.0, 119.0])
def test_a_step_of_the_clock_keeps_the_airs_past_and_leaves_no_thermal_still_to_be_born(step):
    slopes = sl.SunnySlopes(1, DAY, hills())
    drift, track = AirDrift(), slopes.track
    field = None
    for k in range(901):
        t = MORNING + k
        drift.advance(6.0, 0.0, LAT, t)
        track.note(t, drift, LAT)
        if field is None:
            field = make(slopes, t)
        field.update(t, *drift.to_air(LAT, LON))
    past = [track.offset(MORNING + k) for k in range(0, 700, 50)]
    t += step
    drift.advance(6.0, 0.0, LAT, t)
    track.note(t, drift, LAT)
    air = drift.to_air(LAT, LON)
    field.update(t, *air)
    assert track.settled(t) == t and track._t == sorted(track._t)
    assert [track.offset(MORNING + k) for k in range(0, 700, 50)] == past
    up = [th for _, _, th in field._sources_up.values() if th is not None]
    assert len(up) > 20 and all(th.birth <= t for th in up)
    # Its sources send up what they would in a sky made now, but for those already alive.
    again = make(slopes, t, lat=air[0], lon=air[1])
    new = {key: numbers(th) for key, (_, _, th) in again._sources_up.items() if th is not None}
    old = {key: numbers(th) for key, (_, _, th) in field._sources_up.items() if th is not None and th.death > t}
    assert {key: old.get(key) for key in new} == new


def test_a_longer_step_is_another_flight():
    drift, track = AirDrift(), sl.Track()
    for t in (MORNING, MORNING + 10.0, MORNING + 11.0 + sl.GAP_S):
        track.note(t, drift, LAT)
    assert track._t == [MORNING + 11.0 + sl.GAP_S]


def test_water_is_asked_for_at_a_longitude_that_exists(monkeypatch):
    """By the antimeridian a birth's place could be asked for at 180.001."""
    monkeypatch.setattr(sl, "RADIUS_M", 2000.0)  # so that many cross it
    asked = []
    lon = 179.999
    slopes = sl.SunnySlopes(1, DAY, ground_of(lambda la, lo: ridges(la, lo if lo > 0.0 else lo + 360.0), lon=lon),
                            is_wet=lambda la, lo: asked.append(lo) or False)
    noon = 18.0 * 3600.0
    for hour in range(-6, 7, 2):
        make(slopes, t=noon + 3600.0 * hour, lon=lon)
    assert asked and any(lo < 0.0 for lo in asked) and all(-180.0 <= lo <= 180.0 for lo in asked)
