"""X-Plane's cloud map as cloud spots (engine/cloudmap.py, field.ThermalField with spots)."""

import math
import struct

import pytest

from xp_gliding.engine import cloudmap as cm
from xp_gliding.engine import field as f
from xp_gliding.engine.geo import LocalFrame

LAT, LON = 32.6875, -103.2167  # Hobbs, as in E7
NOON = 18.5 * 3600.0  # about 12:30 at Hobbs, as the field's t (zulu)
DAY = 305
STEP = cm.LATTICE_DEG


def lattice(shares, lat0=LAT, lon0=LON, base=2750.0, top=3250.0):
    """Points on a one-minute lattice from a dict {(i, j): share}, i north, j east."""
    dlon = STEP / math.cos(math.radians(lat0))
    return [cm.CloudPoint(lat0 + i * STEP, lon0 + j * dlon, base, top, s) for (i, j), s in shares.items()]


def config(sky=None, **kw):
    sky = sky or f.SKIES["medium_carriers"]
    return f.FieldConfig(seed=7, day=DAY, zi_m=2000.0, sky=sky, **kw)


THREE = (3, 0.7)  # three spots in a cell all cloud: these tests check the counting, not a level
ONE = (1, 0.9)  # one spot a cell, working 0.9 of the time


def test_a_cell_holds_more_spots_the_more_cloud_it_has():
    assert cm.spots_in(0.0, 3) == 0
    assert cm.spots_in(0.02, 3) == 0  # X-Plane's own boundary is not cloud yet
    assert cm.spots_in(0.025, 3) == 1  # any cloud has one
    assert cm.spots_in(0.15, 3) == 2
    assert cm.spots_in(0.3, 3) == 3
    assert cm.spots_in(0.9, 4) == 4
    assert cm.spots_in(float("nan"), 3) == 0
    assert [cm.LEVEL_SPOTS[k][0] for k in ("low", "medium", "high")] == [2, 2, 2]


def test_a_map_made_a_part_at_a_time_is_the_one_made_at_once():
    shares = {(i, j): (0.05 * ((i * 7 + j * 3) % 13)) for i in range(-20, 21) for j in range(-20, 21)}
    points = lattice(shares)
    points.append(cm.CloudPoint(math.nan, LON, 2750.0, 3250.0, 0.5))  # left out, as at once
    points.append(cm.CloudPoint(LAT, LON, 2000.0, 3250.0, 0.6))  # a cell seen again: its first point
    whole = cm.CloudMap(points, THREE, probe_m=2600.0, box=(LAT, LON, 1.0, 1.0))
    build = cm.MapBuild(points, THREE, probe_m=2600.0, box=(LAT, LON, 1.0, 1.0))
    steps, found = 0, None
    while found is None:
        found = build.step(0.0)  # no time to spend: `BUILD_POINTS` a step
        steps += 1
    assert steps == math.ceil(len(points) / cm.BUILD_POINTS) > 2
    assert [(h.key, h.lat, h.lon, h.alt_m, h.p) for h in found.hotspots] ==         [(h.key, h.lat, h.lon, h.alt_m, h.p) for h in whole.hotspots]
    assert found.shares == whole.shares and found.cells == whole.cells and found.points == whole.points
    assert found.base_m == whole.base_m and found.duty_of == whole.duty_of
    assert found._index == whole._index and found.box == whole.box and found.probe_m == 2600.0
    assert sorted(found.near(LAT, LON, 5000.0)) == sorted(whole.near(LAT, LON, 5000.0))
    assert found.alive_per_km2() == whole.alive_per_km2()


def test_only_cloudy_cells_hold_spots_and_keep_their_share():
    m = cm.CloudMap(lattice({(0, 0): 0.0, (0, 1): 0.01, (1, 0): 0.2, (1, 1): 0.6}), THREE)
    assert m.cells == 2
    assert len(m) == 2 + 3
    assert sorted(set(m.shares)) == [0.2, 0.6]
    assert m.points == 4
    assert m.base_m == 2750.0
    assert all(h.p == THREE[1] for h in m.hotspots)
    assert len({h.key for h in m.hotspots}) == len(m)  # each spot its own key


def test_a_spot_is_its_place_so_a_new_sweep_gives_the_same_thermals():
    """The identity of a cloud is its cell: a later sweep, with other cells around and a share that
    moved a little, gives the cell's spot the same thermals."""
    c = config()
    first = cm.CloudMap(lattice({(0, 0): 0.5, (3, 3): 0.4}), THREE)
    later = cm.CloudMap(lattice({(-2, 5): 0.3, (0, 0): 0.45, (4, -1): 0.2}), THREE)
    a = sorted(first.near(LAT, LON, 100.0), key=lambda k: first.hotspots[k].key)
    b = sorted(later.near(LAT, LON, 100.0), key=lambda k: later.hotspots[k].key)
    assert len(a) == len(b) == 3
    slot = math.floor(NOON / c.slot_s)
    ta = [(t.lat, t.lon, t.birth) for k in a for s in (slot - 2, slot - 1, slot) for t in first.generate(c, k, s)]
    tb = [(t.lat, t.lon, t.birth) for k in b for s in (slot - 2, slot - 1, slot) for t in later.generate(c, k, s)]
    assert ta and ta == tb
    # A share that falls a little drops a spot; the others keep their thermals.
    fewer = cm.CloudMap(lattice({(0, 0): 0.15}), THREE)
    kept = sorted(fewer.near(LAT, LON, 100.0), key=lambda k: fewer.hotspots[k].key)
    assert len(kept) == 2
    tk = [(t.lat, t.lon, t.birth) for k in kept for s in (slot - 2, slot - 1, slot) for t in fewer.generate(c, k, s)]
    assert set(tk) <= set(ta)


def test_a_thermal_is_born_in_its_cell_where_x_plane_has_most_cloud():
    c = config()
    centre = cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)
    half_lat = 0.5 * STEP
    half_lon = half_lat / math.cos(math.radians(LAT))
    plain = cm.CloudMap([centre], ONE)
    # X-Plane's cloud only in the cell's north-east quarter.
    asked = []

    def cloud_at(lat, lon):
        asked.append((lat, lon))
        return 0.4 if lat > LAT and lon > LON else 0.0

    refined = cm.CloudMap([centre], ONE, cloud_at=cloud_at)
    found_plain, found = [], []
    for slot in range(0, 40):
        found_plain += plain.generate(c, 0, slot)
        found += refined.generate(c, 0, slot)
    assert len(found_plain) > 20
    # Where none of the points drawn has cloud, no thermal: 1 - (3/4)^6 = 0.82 of them are born.
    assert 0.6 * len(found_plain) < len(found) < len(found_plain)
    lat_c, lon_c = plain.hotspots[0].lat, plain.hotspots[0].lon  # the cell's, within 93 m of the point
    assert abs(lat_c - LAT) * 111320.0 < 93.0 and abs(lon_c - LON) * 111320.0 * math.cos(math.radians(LAT)) < 93.0
    for t in found_plain + found:
        assert abs(t.lat - lat_c) <= half_lat and abs(t.lon - lon_c) <= half_lon
    assert all(t.lat > LAT and t.lon > LON for t in found)
    # The same draws: what X-Plane says chooses among them and moves nothing else.
    assert {(t.birth, t.wgain, t.rgain) for t in found} <= {(t.birth, t.wgain, t.rgain) for t in found_plain}
    assert len(asked) == cm.TRIES * len(found_plain)


def test_a_cell_where_x_plane_has_no_cloud_now_fires_nothing():
    c = config()
    m = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], ONE, cloud_at=lambda lat, lon: 0.01)
    assert not [t for s in range(20) for t in m.generate(c, 0, s)]


def test_a_failing_answer_from_x_plane_takes_the_first_point():
    def broken(lat, lon):
        raise RuntimeError("no weather")

    c = config()
    m = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], ONE, cloud_at=broken)
    plain = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], ONE)
    got = [(t.lat, t.lon) for s in range(10) for t in m.generate(c, 0, s)]
    assert got == [(t.lat, t.lon) for s in range(10) for t in plain.generate(c, 0, s)]


def test_a_spot_works_its_duty_of_the_time():
    c = config()
    for duty in (0.9, 0.5, 0.7):
        m = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], (1, duty))
        busy = 0.0
        for chunk in range(300, 330):
            busy += sum(life for _, _, life in m.cycle_of(c, 0, chunk))
        assert busy / (30 * 86400.0) == pytest.approx(duty, abs=0.06)


def test_carriers_can_be_left_out_of_the_random_field_and_the_sink_follows():
    sky = f.SKIES["medium_carriers"]
    none = sky.without_carriers()
    assert none.carrier_keep == 0.0 and none.blue_keep == sky.blue_keep
    full, bare = config(sky), config(none)
    i, j = math.floor(LAT / full.tile_deg), math.floor(LON / full.tile_deg)
    with_c, without = [], []
    for slot in range(20, 60):
        with_c += f.generate_tile(full, i, j, slot)
        without += f.generate_tile(bare, i, j, slot)
    assert any(f.is_carrier(t.wgain, t.rgain, t.death - t.birth) for t in with_c)
    assert not any(f.is_carrier(t.wgain, t.rgain, t.death - t.birth) for t in without)
    # The blue thermals are the same ones: leaving carriers out moves nothing else.
    blue = [(t.lat, t.lon, t.birth) for t in with_c if not f.is_carrier(t.wgain, t.rgain, t.death - t.birth)]
    assert blue == [(t.lat, t.lon, t.birth) for t in without]
    assert f.mean_flux_gain(bare) < f.mean_flux_gain(full)


def test_the_field_holds_the_random_blue_thermals_and_the_spots_thermals():
    c = config(f.SKIES["medium_carriers"].without_carriers())
    shares = {(i, j): 0.5 for i in range(-1, 2) for j in range(-1, 2)}  # a mass 5.6 km across
    spots = cm.CloudMap(lattice(shares), ONE)
    frame = LocalFrame(LAT, LON)
    field = f.ThermalField(c, frame, spots=spots)
    plain = f.ThermalField(c, frame)
    field.update(NOON, LAT, LON)
    plain.update(NOON, LAT, LON)
    alive, alive_plain = field.alive(NOON), plain.alive(NOON)
    spot_thermals = [t for key, ts in field._tiles.items() if key[0] == f.SPOT_KEY for t in ts if t.birth <= NOON < t.death]
    assert len(alive) == len(alive_plain) + len(spot_thermals)
    assert 3 <= len(spot_thermals) <= 9  # several under one big mass, about 0.9 of nine cells
    medium = f.ThermalField(c, frame, spots=cm.CloudMap(lattice(shares), THREE))
    medium.update(NOON, LAT, LON)
    many = sum(1 for key, ts in medium._tiles.items() if key[0] == f.SPOT_KEY for t in ts if t.birth <= NOON < t.death)
    assert 12 <= many <= 26  # three spots a cell at 0.7: about 19
    for t in spot_thermals:
        assert f.is_carrier(t.wgain, t.rgain, t.death - t.birth)
        assert abs(t.lat - LAT) <= 1.5 * STEP
    # The spots' thermals add to the sink between thermals.
    assert field.environment_sink(800.0, 3.0, 2000.0) < plain.environment_sink(800.0, 3.0, 2000.0)
    # And under the mass there is lift where a spot's thermal is.
    t = max(spot_thermals, key=lambda th: th.wgain)
    assert field.lift_at(t.e, t.n, 800.0, NOON, 3.0, 2000.0) > plain.lift_at(t.e, t.n, 800.0, NOON, 3.0, 2000.0)


def test_a_hotspot_flight_has_no_spots():
    from xp_gliding.engine import hotspots as h
    c = config()
    hs = h.HotspotSet([h.Hotspot(LAT, LON, 1100.0, 1.0)])
    field = f.ThermalField(c, LocalFrame(LAT, LON), hotspots=hs, spots=cm.CloudMap(lattice({(0, 0): 0.5}), ONE))
    assert field.spots is None


# --- the audit of 2026-12-01 ------------------------------------------------------------------------

def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def next_f32(x):
    return struct.unpack("<f", struct.pack("<I", struct.unpack("<I", struct.pack("<f", x))[0] + 1))[0]


def thermals_of(m, c, slots):
    return sorted((t.lat, t.lon, t.birth) for k in range(len(m)) for s in slots for t in m.generate(c, k, s))


def test_a_cell_is_the_same_spot_whatever_the_last_bit_of_its_floats():
    """A one-ULP change of a float32 longitude reseeded the spot's cycle. RADR's latitudes are whole
    minutes (the map of 2026-12-01), its longitudes anywhere: 1856 m east-west."""
    c = config()
    slot = math.floor(NOON / c.slot_s)
    lat, lon = f32(round(LAT * 60.0) / 60.0), f32(LON)
    a = cm.CloudMap([cm.CloudPoint(lat, lon, 2750.0, 3250.0, 0.5)], THREE)
    b = cm.CloudMap([cm.CloudPoint(next_f32(lat), next_f32(lon), 2750.0, 3250.0, 0.5)], THREE)
    assert a.keys() == b.keys()
    ta = [(t.birth, t.wgain) for k in range(len(a)) for s in (slot - 1, slot) for t in a.generate(c, k, s)]
    tb = [(t.birth, t.wgain) for k in range(len(b)) for s in (slot - 1, slot) for t in b.generate(c, k, s)]
    assert ta and ta == tb


def test_each_spot_of_a_cell_and_each_cell_has_its_own_key():
    shares = {(i, j): 0.5 for i in range(-3, 4) for j in range(-3, 4)}
    m = cm.CloudMap(lattice(shares), cm.LEVEL_SPOTS["low"])
    assert len(m.keys()) == len(m) == cm.LEVEL_SPOTS["low"][0] * 49


def test_180_east_and_west_are_one_cell():
    m = cm.CloudMap([cm.CloudPoint(10.0, 180.0, 2750.0, 3250.0, 0.5),
                     cm.CloudPoint(10.0, -180.0, 2750.0, 3250.0, 0.5)], ONE)
    assert m.cells == 1 and m.points == 1
    assert cm.cell_key(10.0, 179.99999) == cm.cell_key(10.0, -180.0)


def test_a_spots_cycle_is_its_own_not_a_hotspot_files_at_the_same_place():
    from xp_gliding.engine import hotspots as h
    c = config()
    spot = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], (1, 0.7))
    kk7 = h.HotspotSet([h.Hotspot(LAT, LON, 1100.0, 0.7)])
    chunk = h.chunk_of(LON, NOON)
    assert spot.cycle_of(c, 0, chunk) != kk7.cycle_of(c, 0, chunk)


@pytest.mark.parametrize("answer", [None, math.nan, math.inf, "not a number"])
def test_no_answer_from_x_plane_places_a_thermal_as_without_it(answer):
    """None from the SDK became -1 and no thermal was ever born; an exception took the first."""
    c = config()
    centre = cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)
    m = cm.CloudMap([centre], ONE, cloud_at=lambda lat, lon: answer)
    plain = cm.CloudMap([centre], ONE)
    got = [(t.lat, t.lon) for s in range(10) for t in m.generate(c, 0, s)]
    assert got and got == [(t.lat, t.lon) for s in range(10) for t in plain.generate(c, 0, s)]


def test_an_infinite_answer_does_not_outrank_a_real_one():
    calls = []

    def cloud_at(lat, lon):
        calls.append((lat, lon))
        return math.inf if len(calls) % cm.TRIES == 1 else (0.3 if len(calls) % cm.TRIES == 4 else 0.0)

    m = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], ONE, cloud_at=cloud_at)
    places = [(LAT + k * 1e-4, LON) for k in range(cm.TRIES)]
    assert m._cloudiest(places) == places[3]


def test_a_birth_is_asked_about_once_and_keeps_its_place_when_the_field_is_built_again():
    """A rebuilt field asked X-Plane again and could move a thermal the pilot was in."""
    c = config(f.SKIES["medium_carriers"].without_carriers())
    answers = {"v": 0.5}
    m = cm.CloudMap(lattice({(i, j): 0.5 for i in range(-1, 2) for j in range(-1, 2)}), ONE,
                    cloud_at=lambda lat, lon: answers["v"] if lat > LAT else 0.0)
    frame = LocalFrame(LAT, LON)
    first = f.ThermalField(c, frame, spots=m)
    first.update(NOON, LAT, LON)
    calls = m.calls
    assert calls and m.calls_loading == calls  # nothing asked ahead here: all while loading
    answers["v"] = 0.0  # X-Plane's clouds gone since: a new ask would find none
    again = f.ThermalField(c, frame, spots=m)
    again.update(NOON, LAT, LON)
    assert m.calls == calls
    assert sorted((t.lat, t.lon) for t in first.thermals()) == sorted((t.lat, t.lon) for t in again.thermals())


def test_asked_ahead_nearest_first_a_few_at_a_time_and_loading_asks_nothing_more():
    c = config(f.SKIES["medium_carriers"].without_carriers())
    asked = []

    def cloud_at(lat, lon):
        asked.append((lat, lon))
        return 0.5

    shares = {(i, j): 0.5 for i in range(-4, 5) for j in range(-4, 5)}
    m = cm.CloudMap(lattice(shares), THREE, cloud_at=cloud_at)
    keys = f.hotspot_keys(m, c, c.range_m, NOON, LAT, LON, prefix=f.SPOT_KEY)
    m.queue(c, keys, LAT, LON)
    assert m.queued > 10
    first = m.resolve(12)
    assert 12 <= first < 12 + cm.TRIES and len(asked) == first
    assert max(abs(lat - LAT) for lat, _ in asked) < 1.5 * STEP  # the nearest cells first
    while m.queued:
        m.resolve(12)
    field = f.ThermalField(c, LocalFrame(LAT, LON), spots=m)
    calls = m.calls
    field.update(NOON, LAT, LON)
    assert m.calls == calls and m.calls_loading == 0
    assert sum(len(ts) for key, ts in field._tiles.items() if key[0] == f.SPOT_KEY) > 0


def test_a_later_map_takes_over_what_was_found_only_at_the_same_height():
    c = config()
    m = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.5)], ONE, cloud_at=lambda lat, lon: 0.5, probe_m=2850.0)
    for s in range(10):
        m.generate(c, 0, s)
    same = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.4)], ONE, cloud_at=lambda lat, lon: 0.0, probe_m=2850.0)
    same.adopt(m)
    assert same._resolved == m._resolved
    higher = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.4)], ONE, cloud_at=lambda lat, lon: 0.0, probe_m=3350.0)
    higher.adopt(m)
    assert not higher._resolved
    # Gemini's audit (2026-12-02): a base read half a metre off is the same height, as `same_spots` has it.
    near = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.4)], ONE, cloud_at=lambda lat, lon: 0.0,
                       probe_m=2850.0 + 0.5)
    near.adopt(m)
    assert near._resolved == m._resolved
    edge = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.4)], ONE, cloud_at=lambda lat, lon: 0.0,
                       probe_m=2850.0 + cm.PROBE_KEEP_M)
    edge.adopt(m)
    assert not edge._resolved
    unknown = cm.CloudMap([cm.CloudPoint(LAT, LON, 2750.0, 3250.0, 0.4)], ONE)
    unknown.adopt(m)
    assert not unknown._resolved  # no height against one: not the same


def test_a_spots_thermal_over_water_is_not_born():
    """The spots bypassed the water: the field's `accept` now sees them, in the air's frame."""
    c = config(f.SKIES["medium_carriers"].without_carriers())
    shares = {(i, j): 0.5 for i in range(-1, 2) for j in range(-1, 2)}
    seen = []

    def wet(lat, lon, birth):
        seen.append((lat, lon, birth))
        return False

    field = f.ThermalField(c, LocalFrame(LAT, LON), accept=wet, spots=cm.CloudMap(lattice(shares), ONE))
    field.update(NOON, LAT, LON)
    assert not any(ts for key, ts in field._tiles.items() if key[0] == f.SPOT_KEY)
    assert any(abs(lat - LAT) < 2 * STEP and abs(lon - LON) < 2 * STEP for lat, lon, _ in seen)


def test_the_spots_sink_is_counted_over_the_maps_own_area():
    """The spots' duty came from the kept box and the area from the whole sweep, a sixth of it."""
    c = config(f.SKIES["medium_carriers"].without_carriers())
    shares = {(i, j): (0.5 if (i + j) % 5 == 0 else 0.0) for i in range(-20, 21) for j in range(-20, 21)}
    m = cm.CloudMap(lattice(shares), THREE)
    assert m.points == 41 * 41
    assert m.area_km2() == pytest.approx(41 * 41 * 1.856 ** 2)
    alive = sum(h.p for h in m.hotspots) / m.area_km2()
    assert m.alive_per_km2() == pytest.approx(alive)
    plain = f.ThermalField(c, LocalFrame(LAT, LON))
    field = f.ThermalField(c, LocalFrame(LAT, LON), spots=m)
    from xp_gliding.engine.hotspots import carrier_mean_flux
    added = alive * 1e-6 * f.MEAN_LIFE_FLUX * carrier_mean_flux(c) * c.sky.carrier_gain * c.sky.carrier_stretch ** 2
    assert field._flux_density - plain._flux_density == pytest.approx(added)


def test_the_field_keeps_its_carriers_beyond_the_maps_box():
    """Outside what the map covers it says nothing: the field's own cloud thermals are there."""
    c = config(f.SKIES["medium_carriers"].without_carriers())
    box = (LAT, LON, 0.2, 0.2 / math.cos(math.radians(LAT)))
    m = cm.CloudMap(lattice({(0, 0): 0.5}), ONE, box=box)
    field = f.ThermalField(c, LocalFrame(LAT, LON), spots=m)
    i_in, j_in = math.floor(LAT / c.tile_deg), math.floor(LON / c.tile_deg)
    i_out = math.floor((LAT + 0.5) / c.tile_deg)
    inside = [t for s in range(20, 60) for t in field._generate((i_in, j_in, s))]
    outside = [t for s in range(20, 60) for t in field._generate((i_out, j_in, s))]
    assert not any(f.is_carrier(t.wgain, t.rgain, t.death - t.birth) for t in inside)
    assert any(f.is_carrier(t.wgain, t.rgain, t.death - t.birth) for t in outside)
    assert m.covers(LAT + 0.1, LON) and not m.covers(LAT + 0.3, LON)
    assert m.covers(LAT, LON + 0.2) and not m.covers(LAT, LON + 0.3)


def test_near_the_pole_looking_for_spots_stays_cheap_and_inside_the_globe():
    """At 89.99 degrees the five searches made about half a million lookups."""
    from xp_gliding.engine import hotspots as h
    lat = 89.99
    points = [cm.CloudPoint(lat - i * STEP / 4, lon, 2750.0, 3250.0, 0.5) for i in range(3) for lon in (-170.0, 0.0, 90.0)]
    m = cm.CloudMap(points, ONE)
    lookups = []
    index = m._index

    class Counting(dict):
        def get(self, key, default=None):
            lookups.append(key)
            return dict.get(self, key, default)

        def items(self):
            lookups.append("items")
            return dict.items(self)

    m._index = Counting(index)
    c = config()
    keys = f.hotspot_keys(m, c, c.range_m, NOON, lat, 10.0, prefix=f.SPOT_KEY)
    assert len(lookups) <= 5 and {k[1] for k in keys} == set(range(len(m)))
    for k in range(len(m)):
        for s in range(30, 40):
            for t in m.generate(c, k, s):
                assert -90.0 <= t.lat <= 90.0 and -180.0 <= t.lon < 180.0


def test_the_same_ground_is_searched_once_in_calm_air():
    from xp_gliding.engine import hotspots as h
    hs = h.HotspotSet([h.Hotspot(LAT, LON, 1100.0, 1.0)])
    calls = []
    near = hs.near
    hs.near = lambda *args: calls.append(args) or near(*args)
    f.hotspot_keys(hs, config(), 10000.0, NOON, LAT, LON)
    assert len(calls) == 1
    calls.clear()
    f.hotspot_keys(hs, config(), 10000.0, NOON, LAT, LON, ground_at=lambda lat, lon, t: (lat, lon + t * 1e-6))
    assert len(calls) == 5


def test_a_deeper_sky_keeps_fewer_of_the_spots_births():
    """Wider thermals, fewer of them: as many of the ground under them as at SPOT_ZI_REF_M."""
    assert cm.spot_keep(1300.0) == cm.spot_keep(cm.SPOT_ZI_REF_M) == 1.0
    assert cm.spot_keep(4000.0) == pytest.approx(0.25)
    assert cm.spot_keep(0.0) == 1.0 and cm.spot_keep(math.nan) == 1.0
    shares = {(i, j): 0.5 for i in range(-5, 6) for j in range(-5, 6)}
    m = cm.CloudMap(lattice(shares), THREE)
    shallow, deep = config(), f.FieldConfig(seed=7, day=DAY, zi_m=4000.0, sky=f.SKIES["medium_carriers"])
    births = lambda c: {(i, chunk, k) for i in range(len(m.hotspots)) for s in range(20, 40)
                        for chunk, k, _, _ in m._births(c, i, s)}
    every, kept = births(shallow), births(deep)
    assert kept < every  # some of the same, never others
    assert len(kept) / len(every) == pytest.approx(0.25, abs=0.05)
    assert m.alive_per_km2(4000.0) == pytest.approx(0.25 * m.alive_per_km2())
    assert m.alive_per_km2(1500.0) == m.alive_per_km2()


def test_a_closed_layer_under_a_high_base_on_low_has_a_sink_and_lift():
    """Every cell cloud, low's spots and width, zi 4667 m (a 3500 m base): with four spots each at
    2.0 the spots' thermals would have covered the ground 2.5 times over and the sink stopped the
    plugin (ValueError)."""
    from xp_gliding.engine import updraft
    from xp_gliding.engine.xpsky import LEVEL_KNOBS
    zi = 3500.0 / 0.75
    sky = f.SKIES["wide_carriers"].with_carrier_stretch(LEVEL_KNOBS["low"][1]).without_carriers()
    c = f.FieldConfig(seed=7, day=DAY, zi_m=zi, sky=sky)
    m = cm.CloudMap(lattice({(i, j): 0.5 for i in range(-6, 7) for j in range(-6, 7)}), cm.LEVEL_SPOTS["low"])
    field = f.ThermalField(c, LocalFrame(LAT, LON), spots=m)
    worst = max(field._flux_density * math.pi * updraft.mean_outer_radius(z / zi, zi) ** 2
                for z in range(50, int(zi), 50))
    assert worst <= f.MAX_SINK_FRAC  # thinned to the reference's share, not only capped
    field.update(NOON, LAT, LON)
    wstar = 3.5
    sinks = [field.environment_sink(z, wstar, zi) for z in range(100, int(zi), 100)]
    assert all(math.isfinite(w) and w <= 0.0 for w in sinks)
    spot_thermals = [t for key, ts in field._tiles.items() if key[0] == f.SPOT_KEY for t in ts
                     if t.birth <= NOON < t.death]
    assert spot_thermals
    t = max(spot_thermals, key=lambda th: th.wgain)
    assert field.lift_at(t.e, t.n, 1500.0, NOON, wstar, zi) > 0.5


def test_hotspots_packed_under_a_high_base_have_a_sink_still():
    """A file's hotspots are not thinned: the field caps the share they cover instead."""
    from xp_gliding.engine import hotspots as h
    spots = h.HotspotSet([h.Hotspot(LAT + 0.002 * i, LON + 0.002 * j, 1000.0, 0.95)
                          for i in range(-15, 16) for j in range(-15, 16)], 0, "packed")
    zi = 4667.0
    c = f.FieldConfig(seed=7, day=DAY, zi_m=zi, sky=f.SKIES["wide_carriers"])
    field = f.ThermalField(c, LocalFrame(LAT, LON), hotspots=spots)
    sinks = [field.environment_sink(z, 3.0, zi) for z in range(100, int(zi), 100)]
    assert all(math.isfinite(w) and w <= 0.0 for w in sinks)
    field.update(NOON, LAT, LON)
    assert math.isfinite(field.lift_at(0.0, 0.0, 1500.0, NOON, 3.0, zi))

# --- in wind: the map drifts with X-Plane's clouds (E8) ------------------------------------------

def drifting(m, east_ms, north_ms, t0, t1):
    """Carry a map's frame at the clouds' drift from t0 to t1, a second at a time."""
    t = t0
    while t <= t1:
        m.drift.advance(east_ms, north_ms, LAT, t)
        t += 1.0
    return m


def test_x_planes_clouds_drift_at_175_times_the_wind_900_m_over_the_ground():
    assert cm.cloud_drift([], [], []) == (0.0, 0.0)
    e, n = cm.cloud_drift([100.0, 2000.0], [4.0, 4.0], [-2.0, -2.0])  # the same at every height
    assert (e, n) == (pytest.approx(7.0), pytest.approx(-3.5))
    e, n = cm.cloud_drift([400.0, 1900.0], [2.0, 12.0], [0.0, 0.0])  # shear: the wind at 900 m
    assert e == pytest.approx(1.75 * (2.0 + 10.0 / 3.0)) and n == 0.0


def test_a_thermal_is_born_where_its_cloud_has_drifted_and_x_plane_is_asked_where_it_is_now():
    c = config(f.SKIES["medium_carriers"].without_carriers())
    shares = {(0, 0): 0.5}
    still = cm.CloudMap(lattice(shares), ONE)
    asked = []
    moving = drifting(cm.CloudMap(lattice(shares), ONE, cloud_at=lambda la, lo: asked.append((la, lo)) or 0.5),
                      10.0, 0.0, NOON - 600.0, NOON)  # 6 km east by now
    pairs = [(a, b) for s in range(30, 50) for a, b in zip(still.generate(c, 0, s), moving.generate(c, 0, s))]
    assert pairs
    for a, b in pairs:  # the same births, each where the clouds are at its birth
        lat, lon = moving.drift.to_ground_at(a.lat, a.lon, a.birth)
        assert (b.lat, b.lon) == (pytest.approx(lat, abs=1e-9), pytest.approx(lon, abs=1e-9))
    east = [(lo - LON) * 111320.0 * math.cos(math.radians(LAT)) for _, lo in asked]
    assert min(east) > 6000.0 - 1300.0 and max(east) < 6000.0 + 1300.0  # its cell, 6 km on


def test_the_field_finds_the_spots_where_the_clouds_are_now():
    c = config(f.SKIES["medium_carriers"].without_carriers(), range_m=3000.0)
    m = drifting(cm.CloudMap(lattice({(0, 0): 0.5}), ONE), 10.0, 0.0, NOON - 1200.0, NOON)  # 12 km east
    frame = LocalFrame(LAT, LON)
    field = f.ThermalField(c, frame, spots=m)
    deg_e = 1.0 / (111320.0 * math.cos(math.radians(LAT)))
    there = LON + 12000.0 * deg_e
    assert any(k[0] == f.SPOT_KEY for k in field.wanted_keys(NOON, LAT, there))
    # Not where the cloud never was (a thermal born under it earlier stays where it was born).
    assert not any(k[0] == f.SPOT_KEY for k in field.wanted_keys(NOON, LAT, LON + 30000.0 * deg_e))
    assert not any(k[0] == f.SPOT_KEY for k in field.wanted_keys(NOON, LAT + 0.2, there))
    assert m.covers(LAT, there, NOON) == m.covers(LAT, LON)


def test_a_later_map_makes_the_births_from_when_it_is_used_and_the_earlier_ones_go_on():
    c = config(f.SKIES["medium_carriers"].without_carriers())
    shares = {(i, j): 0.5 for i in range(-1, 2) for j in range(-1, 2)}
    frame = LocalFrame(LAT, LON)
    first = f.ThermalField(c, frame, spots=cm.CloudMap(lattice(shares), THREE))
    first.update(NOON, LAT, LON)
    alive = {id(th): th for key, ts in first._tiles.items() if key[0] == f.SPOT_KEY for th in ts
             if th.birth <= NOON < th.death}
    assert alive
    later = cm.CloudMap(lattice(shares, lon0=LON + 0.01), THREE)  # another sweep: the clouds moved
    later.t_from = NOON
    assert all(b >= NOON for i in range(len(later.hotspots)) for s in range(40, 50)
               for _, _, b, _ in later._births(c, i, s))
    second = f.ThermalField(c, frame, spots=later)
    second.update(NOON, LAT, LON)
    second.inherit(first, NOON)
    kept = second._tiles[f.INHERIT_KEY]
    assert {id(th) for th in kept} == set(alive)  # every one alive, none born later
    # What the tug flies to: the new map's, none alive yet, and the ones that go on.
    assert set(alive) <= {id(th) for th in second.spot_thermals()}
    th = max(kept, key=lambda t: t.wgain)
    assert second.lift_at(th.e, th.n, 800.0, NOON, 3.0, 2000.0) > 0.5
    last = max(t.death for t in kept)
    second.update(last + 1.0, LAT, LON)
    assert f.INHERIT_KEY not in second._tiles and all(id(t) not in alive for t in second.thermals())
    # A sky rebuilt with the same map keeps what it had inherited, and makes the rest itself.
    third = f.ThermalField(c, frame, spots=later)
    third.update(NOON, LAT, LON)
    third.inherit(second_again := f.ThermalField(c, frame, spots=later), NOON)
    assert f.INHERIT_KEY not in third._tiles
    second_again.update(NOON, LAT, LON)
    second_again.inherit(first, NOON)
    third.inherit(second_again, NOON)
    assert {id(t) for t in third._tiles[f.INHERIT_KEY]} == set(alive)


def test_in_wind_a_new_map_does_not_take_an_earlier_ones_places():
    shares = {(0, 0): 0.5}
    old = cm.CloudMap(lattice(shares), ONE, probe_m=2600.0)
    old._resolved[(7, DAY, next(iter(old.keys())), 0, 0)] = (LAT, LON)
    new = drifting(cm.CloudMap(lattice(shares), ONE, probe_m=2600.0), 5.0, 0.0, 0.0, 3.0)
    new.adopt(old)
    assert not new._resolved
    calm = cm.CloudMap(lattice(shares), ONE, probe_m=2600.0)
    calm.adopt(old)
    assert calm._resolved


# --- in wind a spot's thermals live shorter, so none ends far upwind of its cloud (Neon's T7) -----

LIVES = (720.0, 1800.0)  # a spot's thermals' lives in calm: the field's, long enough for a cloud


def made_in_wind(east_ms, north_ms, shares=None, level=ONE):
    """A map made while X-Plane's clouds drift at (east_ms, north_ms), as the plugin makes it: its
    sweep's frame already carried at that drift."""
    drift = drifting(cm.CloudMap([], ONE), east_ms, north_ms, NOON - 20.0, NOON).drift
    return cm.CloudMap(lattice(shares or {(0, 0): 0.5}), level, drift=drift)


@pytest.mark.parametrize("cloud_ms", [0.0, 1.0, float("nan")])
def test_in_calm_or_a_light_drift_the_spots_thermals_live_as_the_fields(cloud_ms):
    assert cm.spot_lives(LIVES, cloud_ms, 0.0) == LIVES
    assert cm.spot_lives(LIVES, 0.0, cloud_ms) == LIVES


def test_in_wind_a_spots_thermal_ends_at_most_2_5_km_from_its_cloud():
    for kt in (5.0, 10.0, 12.0, 15.0):
        cloud = cm.CLOUD_DRIFT_FACTOR * kt * 0.5144  # X-Plane's clouds in a wind of kt at 900 m
        lo, hi = cm.spot_lives(LIVES, 0.6 * cloud, -0.8 * cloud)  # whichever way
        apart = 0.75 * kt * 0.5144  # the thermal goes with the air
        assert hi * apart == pytest.approx(cm.SPOT_APART_M) or hi == cm.SPOT_LIFE_MIN_S
        assert lo == pytest.approx(max(LIVES[0] * hi / LIVES[1], cm.SPOT_LIFE_MIN_S))
    lo, hi = cm.spot_lives(LIVES, cm.CLOUD_DRIFT_FACTOR * 10.0 * 0.5144, 0.0)
    assert 10.5 * 60.0 < hi < 11.0 * 60.0 and lo == cm.SPOT_LIFE_MIN_S  # 10 kt: 5 to 10.8 min
    lo, hi = cm.spot_lives(LIVES, cm.CLOUD_DRIFT_FACTOR * 15.0 * 0.5144, 0.0)
    assert 7.0 * 60.0 < hi < 7.5 * 60.0  # 15 kt: up to 7.2 min


def test_in_a_gale_a_spots_thermals_still_live_allens_shortest():
    assert cm.spot_lives(LIVES, 40.0, 0.0) == (cm.SPOT_LIFE_MIN_S, cm.SPOT_LIFE_MIN_S)


def test_a_map_made_in_wind_keeps_its_spots_duty_with_shorter_lives():
    c = config()
    cloud = cm.CLOUD_DRIFT_FACTOR * 10.0 * 0.5144  # 10 kt
    lo, hi = cm.spot_lives((cm.CARRIER_MIN_LIFE_S, c.lifetime_max_s), cloud, 0.0)
    for duty in (0.9, 0.5):
        m = made_in_wind(cloud, 0.0, level=(1, duty))
        busy, lives = 0.0, []
        for chunk in range(300, 330):
            cycle = m.cycle_of(c, 0, chunk)
            busy += sum(life for _, _, life in cycle)
            lives += [life for _, _, life in cycle]
        assert busy / (30 * 86400.0) == pytest.approx(duty, abs=0.06)
        assert lo <= min(lives) and max(lives) <= hi


def test_a_maps_lives_are_set_when_it_is_made_not_by_a_later_wind():
    c = config()
    calm = cm.CloudMap(lattice({(0, 0): 0.5}), ONE)
    before = calm.cycle_of(c, 0, 305)
    drifting(calm, 10.0, 0.0, NOON - 20.0, NOON)
    assert calm.cycle_of(c, 0, 305) == before
    assert max(life for _, _, life in before) > 1500.0  # the field's, up to 30 min


def test_a_spots_short_lived_thermal_is_still_a_clouds():
    c = config(f.SKIES["medium_carriers"].without_carriers())
    m = made_in_wind(cm.CLOUD_DRIFT_FACTOR * 15.0 * 0.5144, 0.0)
    got = [t for s in range(20, 60) for t in m.generate(c, 0, s)]
    assert got
    assert all(t.death - t.birth < cm.CARRIER_MIN_LIFE_S for t in got)
    assert all(t.wgain * t.rgain * t.rgain >= f.CARRIER_MIN_FLUX for t in got)
    assert len({t.wgain for t in got}) > len(got) // 2  # drawn, not the fallback's threshold
