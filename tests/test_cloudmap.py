"""X-Plane's cloud map as cloud spots (engine/cloudmap.py, field.ThermalField with spots)."""

import math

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


MEDIUM = cm.LEVEL_SPOTS["medium"]
ONE = (1, 0.9)  # one spot a cell, working 0.9 of the time


def test_a_cell_holds_more_spots_the_more_cloud_it_has():
    assert cm.spots_in(0.0, 3) == 0
    assert cm.spots_in(0.02, 3) == 0  # X-Plane's own boundary is not cloud yet
    assert cm.spots_in(0.025, 3) == 1  # any cloud has one
    assert cm.spots_in(0.15, 3) == 2
    assert cm.spots_in(0.3, 3) == 3
    assert cm.spots_in(0.9, 4) == 4
    assert cm.spots_in(float("nan"), 3) == 0
    assert [cm.LEVEL_SPOTS[k][0] for k in ("low", "medium", "high")] == [4, 3, 2]


def test_only_cloudy_cells_hold_spots_and_keep_their_share():
    m = cm.CloudMap(lattice({(0, 0): 0.0, (0, 1): 0.01, (1, 0): 0.2, (1, 1): 0.6}), MEDIUM)
    assert m.cells == 2
    assert len(m) == 2 + 3
    assert sorted(set(m.shares)) == [0.2, 0.6]
    assert m.points == 4
    assert m.base_m == 2750.0
    assert all(h.p == MEDIUM[1] for h in m.hotspots)
    assert len({h.key for h in m.hotspots}) == len(m)  # each spot its own key


def test_a_spot_is_its_place_so_a_new_sweep_gives_the_same_thermals():
    """The identity of a cloud is its cell: a later sweep, with other cells around and a share that
    moved a little, gives the cell's spot the same thermals."""
    c = config()
    first = cm.CloudMap(lattice({(0, 0): 0.5, (3, 3): 0.4}), MEDIUM)
    later = cm.CloudMap(lattice({(-2, 5): 0.3, (0, 0): 0.45, (4, -1): 0.2}), MEDIUM)
    a = sorted(first.near(LAT, LON, 100.0), key=lambda k: first.hotspots[k].key)
    b = sorted(later.near(LAT, LON, 100.0), key=lambda k: later.hotspots[k].key)
    assert len(a) == len(b) == 3
    slot = math.floor(NOON / c.slot_s)
    ta = [(t.lat, t.lon, t.birth) for k in a for s in (slot - 2, slot - 1, slot) for t in first.generate(c, k, s)]
    tb = [(t.lat, t.lon, t.birth) for k in b for s in (slot - 2, slot - 1, slot) for t in later.generate(c, k, s)]
    assert ta and ta == tb
    # A share that falls a little drops a spot; the others keep their thermals.
    fewer = cm.CloudMap(lattice({(0, 0): 0.15}), MEDIUM)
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
    for t in found_plain + found:
        assert abs(t.lat - LAT) <= half_lat and abs(t.lon - LON) <= half_lon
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
    medium = f.ThermalField(c, frame, spots=cm.CloudMap(lattice(shares), MEDIUM))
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
