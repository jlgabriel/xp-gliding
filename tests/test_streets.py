"""Thermal streets (`engine/streets.py`), in the field, its lift and the clouds' catalogue."""
import json
import math
import pathlib
import statistics

import pytest

from xp_gliding.engine import field as f, streets as sr
from xp_gliding.engine.clouds import CloudCatalog, CloudParams, carries_cloud
from xp_gliding.engine.geo import LocalFrame

LAT, LON, T = 32.7, -103.2, 20 * 3600.0
WSTAR, ZI = 3.0, 2000.0
SPACING = sr.ASPECT * ZI
WIDE = f.SKIES["wide_carriers"]
GOLDEN = json.loads((pathlib.Path(__file__).parent / "data" / "calm_sky.json").read_text(encoding="utf-8"))


def wind(kt, from_deg=270.0):
    a = math.radians(from_deg)
    return [0.0, 4000.0], [-kt * sr.KT_MS * math.sin(a)] * 2, [-kt * sr.KT_MS * math.cos(a)] * 2


def streets_of(strength, axis=90.0, seed=1, lat_ref=35.0):
    return sr.Streets(seed, 305, sr.Plan(strength, axis, SPACING, lat_ref=lat_ref))


def make(streets, seed=1, lat=LAT, lon=LON, t=T, range_m=10000.0, frame=None, accept=None):
    config = f.FieldConfig(seed=seed, day=305, sky=WIDE, range_m=range_m, streets=streets)
    field = f.ThermalField(config, frame or LocalFrame(lat, lon), accept)
    field.update(t, lat, lon)
    field.build_some(math.inf)  # the tiles of the streets' margin
    return field


def numbers(th):
    return th.lat, th.lon, th.birth, th.death, th.wgain, th.rgain, th.gain, th.stretch, th.depth


def as_set(thermals):
    return {numbers(th) for th in thermals}


def near(field, max_m):
    """The thermals within max_m of the frame's origin."""
    return as_set(th for th in field.thermals() if math.hypot(th.e, th.n) < max_m)


def points(count=400, half=5000.0):
    return [((i * 733) % 9973 / 9973 * 2 * half - half, (i * 1291) % 9967 / 9967 * 2 * half - half,
             ZI * (0.05 + 0.9 * ((i * 37) % 100) / 100.0)) for i in range(count)]


# --- a calm sky is today's -------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(GOLDEN))
@pytest.mark.parametrize("with_calm_streets", [False, True])
def test_a_calm_sky_is_the_one_from_before_streets(name, with_calm_streets):
    """Against values saved from the code of 2.10.1. Not to the last bit here, since sin and exp
    differ in it between systems; the next test asks for every bit, within one system."""
    case = GOLDEN[name]
    kw = dict(case["config"], sky=f.SKIES[case["config"]["sky"]])
    if with_calm_streets:
        kw["streets"] = sr.Streets(kw["seed"], kw["day"])
        kw["streets"].consider(case["t"], *wind(7.9), 0.75 * kw["zi_m"], sr.ASPECT * kw["zi_m"], case["lat"])
    field = f.ThermalField(f.FieldConfig(**kw), LocalFrame(case["lat"], case["lon"]))
    field.update(case["t"], case["lat"], case["lon"])
    thermals = sorted(field.thermals(), key=lambda th: (th.lat, th.lon, th.birth))
    assert len(thermals) == case["count"]
    for th, saved in zip(thermals[::max(1, len(thermals) // 60)], case["thermals"]):
        assert numbers(th) == pytest.approx(saved, rel=1e-12)
    for e, n, z, w in case["lift"]:
        assert field.lift_at(e, n, z, case["t"], case["wstar"], kw["zi_m"]) == pytest.approx(w, abs=1e-9)


def test_with_no_strength_every_bit_is_the_same():
    plain, calm = make(None), make(streets_of(0.0))
    assert calm.wanted_keys(T, LAT, LON) == plain.wanted_keys(T, LAT, LON)
    assert as_set(calm.thermals()) == as_set(plain.thermals())
    for e, n, z in points():
        assert calm.lift_at(e, n, z, T, WSTAR, ZI) == plain.lift_at(e, n, z, T, WSTAR, ZI)


# --- when ------------------------------------------------------------------------------------


def test_the_strength_grows_steadily_with_the_wind():
    s = [sr.wanted(*wind(kt), 1500.0)[0] for kt in range(0, 31)]
    assert s[:9] == [0.0] * 9
    assert all(b > a for a, b in zip(s[8:18], s[9:19]))
    assert max(b - a for a, b in zip(s, s[1:])) < 0.16  # no switch: a knot changes it by little
    assert s[18:] == pytest.approx([1.0] * 13)
    assert s[10] == pytest.approx(0.104) and s[15] == pytest.approx(0.784)


@pytest.mark.parametrize("from_deg, axis", [(270, 90), (90, 90), (0, 0), (180, 0), (225, 45), (300, 120)])
def test_the_axis_is_the_winds(from_deg, axis):
    assert sr._axis_apart(sr.wanted(*wind(20, from_deg), 1500.0)[1], axis) < 1e-6


def test_a_wind_that_turns_with_height_weakens_them():
    def turning(total_deg):
        hs = [100.0 * k for k in range(31)]
        ds = [math.radians(270.0 + total_deg * h / 1500.0) for h in hs]
        return hs, [-10.3 * math.sin(d) for d in ds], [-10.3 * math.cos(d) for d in ds]
    s = [sr.wanted(*turning(a), 1500.0)[0] for a in (0, 30, 90, 180)]
    assert s[0] == s[1] == pytest.approx(1.0)
    assert 0.0 < s[2] < 1.0
    assert s[3] == 0.0


def test_a_wind_that_is_not_a_number_makes_no_streets():
    assert sr.wanted([0.0, 3000.0], [math.nan] * 2, [1.0] * 2, 1500.0) == (0.0, 0.0)


# --- where -----------------------------------------------------------------------------------


def test_the_same_day_gives_the_same_streets_and_another_day_others():
    a, b = make(streets_of(1.0)), make(streets_of(1.0))
    assert as_set(a.thermals()) == as_set(b.thermals())
    assert as_set(make(sr.Streets(1, 306, sr.Plan(1.0, 90.0, SPACING, lat_ref=35.0))).thermals()) != as_set(a.thermals())


def test_the_streets_do_not_depend_on_the_origin_nor_on_where_the_glider_is():
    here = make(streets_of(1.0))
    frame = LocalFrame(LAT + 0.1, LON - 0.05)
    moved = make(streets_of(1.0), frame=frame)
    assert as_set(here.thermals()) == as_set(moved.thermals())
    other = make(streets_of(1.0), lat=LAT + 0.05, lon=LON + 0.05)
    mine = [th for th in here.thermals() if math.hypot(th.e, th.n) < 1500.0]
    assert mine and as_set(mine) <= as_set(other.thermals())
    for e, n, z in points(100, 1500.0):
        lat, lon = here.frame.to_latlon(e, n)
        assert moved.lift_at(*frame.to_enu(lat, lon), z, T, WSTAR, ZI) == pytest.approx(
            here.lift_at(e, n, z, T, WSTAR, ZI), abs=0.03)  # thermals a few metres off, `geo.py`


def test_only_the_place_changes_and_only_across_the_wind():
    plain, full = make(None, range_m=15000.0), make(streets_of(1.0), range_m=15000.0)
    drawn = {numbers(th)[2:]: th for th in plain.thermals()}
    moves = []
    for th in full.thermals():
        old = drawn.get(numbers(th)[2:])
        if old is None:
            continue  # from a tile the wider reach adds
        assert abs(th.e - old.e) < 0.01  # a west wind: nothing moves along it
        moves.append(abs(th.n - old.n))
    assert len(moves) == len(drawn) > 100
    assert max(moves) <= streets_of(1.0).margin_m * 1.05
    assert statistics.mean(moves) > 500.0


@pytest.mark.parametrize("axis", [0.0, 35.0, 90.0, 160.0])
def test_thermals_end_up_near_their_line_some_closer_than_others(axis):
    streets = streets_of(1.0, axis)
    plan = streets.plans[0]
    shares = []
    for th in make(streets, range_m=15000.0).thermals():
        along, across, _, _ = streets._chart(plan, th.lat, th.lon)
        line, left, right = streets._between(plan, across, along)
        if across - left > right - across:
            line, left = line + 1, right
        if streets._strength(line, along) == 1.0:
            shares.append(abs(across - left) / SPACING)
    shares.sort()
    assert len(shares) > 100
    assert shares[len(shares) // 2] < 0.05  # half within 280 m
    assert shares[int(0.95 * len(shares))] > 0.10  # and a few stray over 560 m: not a ruled line


def test_a_thermal_goes_to_its_nearest_line_and_stays_put_if_that_one_has_faded():
    streets = alternating(1.0, 0.0)
    plan = streets.plans[0]
    moved = still = 0
    for th in make(None, range_m=15000.0).thermals():
        along, across, _, _ = streets._chart(plan, th.lat, th.lon)
        k0 = math.floor(across / SPACING)
        off, line = min((abs(across - streets._line(plan, k, along)), k) for k in range(k0 - 2, k0 + 4))
        place = streets.place(th.lat, th.lon, th.birth, 0.0)
        if line % 2:
            assert place == (th.lat, th.lon)
            still += 1
        else:
            now = abs(streets._chart(plan, *place)[1] - streets._line(plan, line, along))
            assert now == pytest.approx(sr.LOOSE_MIN * off, abs=0.5)
            moved += 1
    assert min(moved, still) > 50


@pytest.mark.parametrize("axis", [0.0, 90.0])
def test_a_thermal_born_beside_its_tile_is_not_missed(axis):
    """All those within the range, whatever tile drew them: the same as reaching much farther. The
    range ends a little past a line, whose thermals come from farther out."""
    range_m, params = 6500.0, CloudParams()
    params.range_m = params.keep_range_m = range_m
    count = 0
    for seed in range(1, 7):
        small = make(streets_of(1.0, axis, seed), seed, range_m=range_m)
        large = make(streets_of(1.0, axis, seed), seed, range_m=15000.0)
        assert near(small, range_m) == near(large, range_m)
        catalog = CloudCatalog(small.config, small.frame, params)
        while catalog.update(T, LAT, LON) or not catalog.started:
            pass
        clouds = {numbers(th) for th in large.thermals()
                  if math.hypot(th.e, th.n) < range_m and carries_cloud(th, params)}
        assert near(catalog, range_m) == clouds
        count += len(clouds)
    assert count > 60


def test_flying_into_a_new_tile_loads_the_margin_a_little_at_a_time():
    """All at once it was a hitch at every tile, a third longer with streets than without."""
    field = make(streets_of(1.0))
    lon = LON + field.config.tile_deg
    before = set(field._tiles)
    field.update(T, LAT, lon)
    assert field.building and set(field._tiles) <= before  # no tile was loaded in the update
    field.build_some(0.0)
    assert len(set(field._tiles) - before) == 1
    field.build_some(math.inf)
    field.update(T, LAT, lon)
    assert not field.building and set(field._tiles) == field.wanted_keys(T, LAT, lon)


def test_a_new_sky_has_every_thermal_in_reach_at_once():
    config = make(streets_of(1.0)).config
    field = f.ThermalField(config, LocalFrame(LAT, LON))
    field.update(T, LAT, LON)
    assert field.building
    assert field.wanted_keys(T, LAT, LON, margin=False) <= set(field._tiles)


def test_the_lines_are_not_in_the_same_place_every_day():
    """Two days with one wind and one depth would have had their lines within 840 m of each other."""
    phases = [sr.Streets(1, day).phase for day in range(200)]
    assert all(0.0 <= p < 1.0 for p in phases)
    assert all(15 < sum(k <= 5.0 * p < k + 1 for p in phases) < 65 for k in range(5))
    a, b = sr.Streets(1, 1, sr.Plan(1.0, 90.0, SPACING, lat_ref=35.0)), sr.Streets(1, 1, sr.Plan(1.0, 90.0, SPACING, lat_ref=35.0))
    assert a.phase == b.phase


def test_the_lines_are_uneven_and_have_gaps():
    streets = streets_of(1.0)
    plan = streets.plans[0]
    gaps = [streets._line(plan, k + 1, 7000.0) - streets._line(plan, k, 7000.0) for k in range(300)]
    assert statistics.mean(gaps) == pytest.approx(SPACING, rel=0.02)
    assert min(gaps) > 0.7 * SPACING - 1.0 and max(gaps) < 1.3 * SPACING + 1.0
    assert statistics.pstdev(gaps) > 0.08 * SPACING
    whole, runs = 0, []
    for line in range(40):
        run = 0
        for k in range(1000):  # 500 km of each line
            if streets._strength(line, 500.0 * k) > 0.5:
                whole, run = whole + 1, run + 1
            elif run:
                runs.append(0.5 * run)
                run = 0
    assert 0.75 < whole / 40000 < 0.92
    assert 20.0 < statistics.median(runs) < 80.0  # km


# --- the lift --------------------------------------------------------------------------------


def lines_of(streets, share, half=10000.0, step=200.0):
    """Points (e, n) on the lines of an east-west street (share 0) or at that share of the way to
    the next, with how whole the lines beside them are."""
    plan, frame = streets.plans[-1], LocalFrame(LAT, LON)
    rows = []
    first = math.floor(streets._chart(plan, LAT, LON)[1] / SPACING)
    for line in range(first - 1, first + 3):
        row = []
        for k in range(int(2 * half / step) + 1):
            e = -half + k * step
            along, across, scale, _ = streets._chart(plan, *frame.to_latlon(e, 0.0))
            a, b = streets._line(plan, line, along), streets._line(plan, line + 1, along)
            n = -(a + share * (b - a) - across) * math.cos(math.radians(LAT)) * sr.RADIUS_M / scale
            row.append((e, n, streets._strength(line, along), streets._strength(line + 1, along)))
        rows += [p for p in row if abs(p[1]) < half]
    return rows


def test_air_rises_along_the_lines_and_sinks_between_and_the_whole_keeps_its_mean():
    """The numbers of the design, over 20 skies at 1000 m."""
    on, mid, whole, calm, peak, calm_peak = [], [], [], [], 0.0, 0.0
    for seed in range(1, 21):
        streets = streets_of(1.0, seed=seed)
        full, plain = make(streets, seed, range_m=14500.0), make(None, seed, range_m=14500.0)
        w = [full.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n, _, _ in lines_of(streets, 0.0)]
        on += w
        mid += [full.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n, _, _ in lines_of(streets, 0.5)]
        grid = [(-10000.0 + 500.0 * i, -10000.0 + 500.0 * j) for i in range(41) for j in range(41)]
        whole += [full.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n in grid]
        calm += [plain.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n in grid]
        cores = [(th.e, th.n) for th in full.alive(T) if math.hypot(th.e, th.n) < 10000.0]
        peak = max([peak] + [full.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n in cores])
        cores = [(th.e, th.n) for th in plain.alive(T) if math.hypot(th.e, th.n) < 10000.0]
        calm_peak = max([calm_peak] + [plain.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n in cores])
    assert statistics.mean(on) >= 0.5
    assert statistics.mean(mid) <= -0.3
    assert statistics.mean(whole) == pytest.approx(statistics.mean(calm), abs=0.05)
    assert peak <= 1.1 * calm_peak


def test_the_lift_changes_steadily_from_one_sky_to_the_other():
    along, between = [], []
    for strength in (0.0, 0.25, 0.5, 0.75, 1.0):
        on, mid = [], []
        for seed in range(1, 9):
            streets = streets_of(strength, seed=seed)
            field = make(streets, seed, range_m=14500.0)
            on += [field.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n, _, _ in lines_of(streets, 0.0)]
            mid += [field.lift_at(e, n, 1000.0, T, WSTAR, ZI) for e, n, _, _ in lines_of(streets, 0.5)]
        along.append(statistics.mean(on))
        between.append(statistics.mean(mid))
    assert along == sorted(along)
    assert between == sorted(between, reverse=True)


def test_a_street_brings_its_own_sink_and_takes_it_away_where_it_ends():
    """Juan Luis's third point: no band of sink without the clouds that explain it."""
    streets = streets_of(1.0)
    seen = {0: 0, 1: 0, 2: 0}
    for seed in range(1, 9):
        streets = streets_of(1.0, seed=seed)
        for e, n, left, right in lines_of(streets, 0.5, 14000.0):
            wave, share = streets.at(*LocalFrame(LAT, LON).to_latlon(e, n), T)
            assert wave == pytest.approx(-0.5 * (left + right), abs=0.02)
            if left == right == 0.0:
                assert wave == share == 0.0
                seen[0] += 1
            seen[1] += (left == 0.0) != (right == 0.0)
            seen[2] += left == right == 1.0
    assert min(seen.values()) > 0


def alternating(even, odd):
    """Streets whose lines are as whole as said, one yes and one no, all along."""
    class Lines(sr.Streets):
        def _strength(self, line, along):
            return odd if line % 2 else even
    return Lines(1, 305, sr.Plan(1.0, 90.0, SPACING, lat_ref=35.0))


@pytest.mark.parametrize("even, odd", [(1.0, 1.0), (1.0, 0.0), (0.3, 0.8)])
def test_the_streets_add_no_air(even, odd):
    """What rises along a line sinks beside it: zero in the mean from one line to the next, also
    beside a line that has faded out."""
    streets = alternating(even, odd)
    _, across, scale, _ = streets._chart(streets.plans[0], LAT, LON)
    along = streets._chart(streets.plans[0], LAT, LON)[0]
    line = math.floor(across / SPACING)
    for k in (line, line + 1):
        a, b = streets._line(streets.plans[0], k, along), streets._line(streets.plans[0], k + 1, along)
        waves = [streets.at(LAT - math.degrees((a + (b - a) * (i + 0.5) / 500 - across)
                                               * math.cos(math.radians(LAT)) / scale), LON, T)[0]
                 for i in range(500)]
        assert max(waves) > 0.25 and min(waves) < -0.4
        assert statistics.mean(waves) == pytest.approx(0.0, abs=0.004)


@pytest.mark.parametrize("lat", [-22.5, -25.0, 30.0, 35.0, 60.0])
def test_no_street_ends_because_of_its_latitude(lat):
    """There was a gap in every street each 5 degrees, 120 km from Namibia's gliding."""
    whole = streets_of(1.0, axis=0.0, lat_ref=lat)
    plan = whole.plans[0]
    for k in range(400):
        at = lat - 0.2 + 0.001 * k
        along, across, _, fade = whole._chart(plan, at, 15.0)
        assert fade == 1.0
        line, left, right = whole._between(plan, across, along)
        near = math.cos(0.5 * math.pi * (across - left) / (right - left)) ** 2
        own = near * whole._strength(line, along) + (1.0 - near) * whole._strength(line + 1, along)
        assert whole.at(at, 15.0, T)[1] == pytest.approx(own)
    spacing = plan.spacing_m * math.cos(math.radians(lat)) / math.cos(math.radians(plan.lat_ref))
    assert spacing == pytest.approx(SPACING)


def test_the_plan_is_right_at_the_latitude_it_was_made_at():
    streets = sr.Streets(1, 305)
    assert streets.consider(T, *wind(20), 1500.0, SPACING, -23.9).lat_ref == -25.0
    assert streets.consider(T, *wind(20), 1500.0, SPACING, 10.0) is None  # flying on changes nothing
    # A change of wind keeps it too, or every line would move, unless the glider is far by then.
    assert streets.consider(T + 1000.0, *wind(20, 0.0), 1500.0, SPACING, -20.1).lat_ref == -25.0
    assert streets.consider(T + 2000.0, *wind(20), 1500.0, SPACING, -19.8).lat_ref == -20.0
    assert sr.Plan(1.0, 0.0, SPACING, lat_ref=89.0).lat_ref == sr.MAX_LAT_DEG


@pytest.mark.parametrize("now, then, far", [
    ((0.0, 0.0), (1.0, 90.0), True), ((1.0, 90.0), (0.3, 90.0), True), ((1.0, 90.0), (1.0, 45.0), True),
    ((1.0, 175.0), (1.0, 5.0), False), ((1.0, 90.0), (0.6, 100.0), False), ((0.2, 90.0), (0.2, 0.0), False)])
def test_only_a_large_change_is_another_sky(now, then, far):
    assert streets_of(*now).far_off(*then) == far


def test_flights_from_two_places_near_have_the_same_lines():
    """Two gliders 40 km apart, in one wind: the same thermals and lift wherever both reach."""
    def flight(lat, lon):
        streets = sr.Streets(1, 305)
        streets.consider(T, *wind(20), 1500.0, SPACING, lat)
        return make(streets, lat=lat, lon=lon, range_m=30000.0)

    a, b = flight(33.10, -70.6), flight(33.45, -70.5)
    assert a.streets.same_as(b.streets)
    between = LocalFrame(33.28, -70.55)

    def seen(field):
        return as_set(th for th in field.thermals()
                      if math.hypot(*between.to_enu(th.lat, th.lon)) < 6000.0)
    assert len(seen(a)) > 20 and seen(a) == seen(b)
    for k in range(200):
        lat, lon = 33.23 + 0.0005 * k, -70.6 + 0.0005 * k
        assert a.streets.at(lat, lon, T) == b.streets.at(lat, lon, T)


def test_a_long_flight_across_a_rounding_limit_keeps_its_lines():
    """32.5 degrees, where a flight that began there would take another latitude."""
    streets = sr.Streets(1, 305)
    streets.consider(T, *wind(20), 1500.0, SPACING, 33.4)
    whole = [streets.at(33.4 - 0.002 * k, -70.6, T) for k in range(900)]  # 200 km south, to 31.6
    for k in range(900):
        assert streets.consider(T + 6.0 * k, *wind(20), 1500.0, SPACING, 33.4 - 0.002 * k) is None
    assert whole == [streets.at(33.4 - 0.002 * k, -70.6, T) for k in range(900)]
    assert max(share for _, share in whole) > 0.9
    # And the wind a little stronger there, or turned: the lines are in the same place, or the axis's.
    weaker = sr.Streets(1, 305)
    weaker.consider(T, *wind(12), 1500.0, SPACING, 33.4)
    plan = weaker.consider(T + 5400.0, *wind(20), 1500.0, SPACING, 31.6)
    assert plan.strength == 1.0 and plan.lat_ref == 35.0
    other = sr.Streets(1, 305)
    other.consider(T, *wind(20), 1500.0, SPACING, 31.6)
    assert other.plans[0].lat_ref == 30.0


def test_the_lift_has_no_steps():
    """Across lines and midways."""
    for lat in (LAT, 35.0):
        streets = streets_of(1.0, axis=70.0)
        frame = LocalFrame(lat, LON)
        for e in (-7000.0, 0.0, 9000.0):
            last = None
            for k in range(3001):
                wave, share = streets.at(*frame.to_latlon(e, -15000.0 + 10.0 * k), T)
                assert last is None or (abs(wave - last[0]) < 0.03 and abs(share - last[1]) < 0.03)
                last = wave, share


def test_overlapping_thermals_count_as_the_strongest_in_a_street():
    field = make(streets_of(1.0))
    streets = field.streets
    e, n, _, _ = next(p for p in lines_of(streets, 0.0) if p[2] == 1.0 and math.hypot(p[0], p[1]) < 5000)
    lat, lon = field.frame.to_latlon(e, n)
    wave, share = streets.at(lat, lon, T)
    assert wave == pytest.approx(1.0, abs=1e-3) and share == pytest.approx(1.0, abs=1e-3)

    def lift(count):
        only = make(streets)
        for th in list(only.thermals()):
            only._grid_remove(th)
        for _ in range(count):
            th = f.Thermal(lat, lon, T - 600.0, T + 600.0, 1.0, 1.0)
            th.e, th.n = e, n
            only._grid_add(th)
        return only.lift_at(e, n, 1000.0, T, WSTAR, ZI)
    assert lift(1) > 2.0
    assert lift(3) == pytest.approx(lift(1), abs=0.02)


def test_no_streets_sink_where_no_thermal_can_be_born():
    """Over the sea, say. The even sink stays, as without streets."""
    sea = make(streets_of(1.0), accept=lambda lat, lon, birth: False)
    assert sea.street_share == 0.0
    assert not list(sea.thermals())
    we = sea.environment_sink(1000.0, WSTAR, ZI)
    assert all(sea.lift_at(e, n, 1000.0, T, WSTAR, ZI) == pytest.approx(we) for e, n, _ in points(50))
    half = make(streets_of(1.0), accept=lambda lat, lon, birth: lon < LON)
    assert 0.3 < half.street_share < 0.7
    assert make(streets_of(1.0), accept=lambda *a: True).street_share == 1.0


# --- when the wind changes -------------------------------------------------------------------


def settle(field, t, lat=LAT, lon=LON):
    field.update(t, lat, lon)
    while not field.build_some(1.0):
        pass
    field.update(t, lat, lon)


def changing_sky():
    """A sky with a north wind of 20 kt from T on, before in a west one; its new plan's start."""
    streets = sr.Streets(1, 305)
    streets.consider(T - 3600.0, *wind(20), 1500.0, SPACING, LAT)
    return streets, T + sr.LEAD_S


@pytest.mark.parametrize("before_kt", [0, 20])
def test_nothing_alive_moves_when_the_wind_changes(before_kt):
    streets = sr.Streets(1, 305)
    streets.consider(T - 3600.0, *wind(before_kt), 1500.0, SPACING, LAT)
    field = make(streets)
    alive = {id(th): (th, numbers(th), th.e, th.n) for th in field.alive(T)}
    lift = [field.lift_at(e, n, z, T, WSTAR, ZI) for e, n, z in points(100)]
    plan = streets.consider(T, *wind(20, 0.0), 1500.0, SPACING, LAT)
    assert plan.t_from == T + sr.LEAD_S and plan.axis_deg == 0.0
    field.update(T, LAT, LON)
    assert field.building  # drawn again a little a frame, not in this update
    settle(field, T)
    assert [field.lift_at(e, n, z, T, WSTAR, ZI) for e, n, z in points(100)] == lift
    now = {id(th): (th, numbers(th), th.e, th.n) for th in field.alive(T)}
    assert all(now[k] == v for k, v in alive.items())  # the same objects, where they were
    # Half an hour later they have all gone, and the sky is the one drawn with the new plan.
    later = T + 3700.0
    settle(field, later)
    fresh = make(sr.Streets(1, 305, sr.Plan(1.0, 0.0, SPACING, lat_ref=35.0)), t=later)
    assert as_set(field.alive(later)) and near_alive(field, later) == near_alive(fresh, later)


def near_alive(field, t):
    return as_set(th for th in field.alive(t) if math.hypot(th.e, th.n) < 9000.0)


def test_the_lift_goes_from_one_plan_to_the_next_without_a_step():
    streets, start = changing_sky()
    streets.consider(T, *wind(20, 0.0), 1500.0, SPACING, LAT)
    places = [LocalFrame(LAT, LON).to_latlon(e, n) for e, n, _ in points(20)]
    for lat, lon in places:
        last = streets.at(lat, lon, T)
        for k in range(1, 1100):
            now = streets.at(lat, lon, T + k)
            assert abs(now[0] - last[0]) < 0.005 and abs(now[1] - last[1]) < 0.005
            last = now
        only = sr.Streets(1, 305, sr.Plan(1.0, 0.0, SPACING, lat_ref=35.0)).at(lat, lon, T)
        assert last == pytest.approx(only)


def test_loading_order_does_not_change_the_sky_across_a_change_of_plan():
    """One field that lived through two changes, one that drew the sky after them."""
    streets, _ = changing_sky()
    lived = make(streets)
    for k, from_deg in enumerate((0.0, 300.0)):
        streets.consider(T + 600.0 * k, *wind(20, from_deg), 1500.0, SPACING, LAT)
        settle(lived, T + 600.0 * k)
    fresh = make(streets, t=T + 600.0)
    assert len(streets.plans) == 3
    assert near(lived, 9000.0) == near(fresh, 9000.0)


def test_two_changes_before_the_births_are_drawn_again():
    streets, _ = changing_sky()
    field = make(streets)
    streets.add(sr.Plan(0.5, 0.0, SPACING, T + 100.0, 35.0))
    field.update(T, LAT, LON)
    streets.add(sr.Plan(1.0, 45.0, SPACING, T + 400.0, 35.0))
    settle(field, T)
    assert near(field, 9000.0) == near(make(streets), 9000.0)


def test_births_are_ready_by_the_time_they_are_due_even_if_nobody_builds():
    streets, start = changing_sky()
    field = make(streets)
    streets.consider(T, *wind(20, 0.0), 1500.0, SPACING, LAT)
    field.update(T, LAT, LON)
    assert near(field, 9000.0) != near(make(streets), 9000.0)
    field.update(start, LAT, LON)
    assert not field.building
    assert near(field, 9000.0) == near(make(streets, t=start), 9000.0)


@pytest.mark.parametrize("changes", [0, 1])
def test_every_cloud_has_its_thermal(changes):
    """The field and the catalogue load apart: the same thermals, with a change of wind between."""
    streets, _ = changing_sky()
    field = make(streets)
    params = CloudParams()
    catalog = CloudCatalog(field.config, field.frame, params)

    def load():
        catalog.update(T, LAT, LON)
        for _ in range(5000):
            if not catalog.update(T, LAT, LON):
                return
        raise AssertionError("still loading")
    load()
    kept = [th for th in catalog.thermals() if th.birth <= T]
    if changes:
        streets.consider(T, *wind(20, 0.0), 1500.0, SPACING, LAT)
        settle(field, T)
        load()
    assert catalog.loaded_within_m(LAT, LON) == math.inf
    mine = near(catalog, 9000.0)
    assert len(mine) > 40
    assert mine == {numbers(th) for th in field.thermals()
                    if math.hypot(th.e, th.n) < 9000.0 and carries_cloud(th, params)}
    ids = {id(th) for th in catalog.thermals()}
    assert all(id(th) in ids for th in kept)  # a cloud in the sky keeps its own thermal


def test_the_catalogue_never_shows_a_cloud_of_the_old_plan():
    """Until its tiles are drawn again it lacks births to come; it has none that will not happen."""
    streets, start = changing_sky()
    field = make(streets)
    catalog = CloudCatalog(field.config, field.frame)
    for _ in range(3000):
        catalog.update(T, LAT, LON)
    streets.consider(T, *wind(20, 0.0), 1500.0, SPACING, LAT)
    catalog.update(T, LAT, LON)
    assert catalog.missing
    assert all(th.birth < start for th in catalog.thermals())
    assert catalog.loaded_within_m(LAT, LON) == 0.0


# --- plans -----------------------------------------------------------------------------------


def test_small_changes_of_wind_make_no_plan():
    streets = sr.Streets(1, 305)
    assert streets.consider(T, *wind(15), 1500.0, SPACING, LAT).t_from == -math.inf
    for k in range(200):
        kt, from_deg = 15.0 + 0.7 * math.sin(k), 270.0 + 6.0 * math.cos(1.7 * k)
        assert streets.consider(T + 5.0 * k, *wind(kt, from_deg), 1500.0, SPACING, LAT) is None


def test_plans_come_apart_in_time_and_calm_always_ends_them():
    streets = sr.Streets(1, 305)
    streets.consider(T, *wind(20), 1500.0, SPACING, LAT)
    one = streets.consider(T + 10.0, *wind(20, 300.0), 1500.0, SPACING, LAT)
    assert one is not None
    assert streets.consider(T + 60.0, *wind(20, 0.0), 1500.0, SPACING, LAT) is None  # too soon
    assert streets.consider(T + 60.0 + sr.MIN_PLAN_S, *wind(20, 0.0), 1500.0, SPACING, LAT) is not None
    light = sr.Streets(1, 305)
    assert light.consider(T, *wind(10), 1500.0, SPACING, LAT).strength == pytest.approx(0.10)
    assert light.consider(T + 600.0, *wind(5), 1500.0, SPACING, LAT).strength == 0.0
    assert light.consider(T + 1200.0, *wind(5, 90.0), 1500.0, SPACING, LAT) is None
    light.forget_before(T + 3600.0)
    assert len(light.plans) == 1 and not light.active


def test_a_clock_put_back_past_a_change_takes_the_wind_there_is():
    streets = sr.Streets(1, 305)
    streets.consider(T, *wind(0), 1500.0, SPACING, LAT)
    streets.consider(T + 600.0, *wind(20), 1500.0, SPACING, LAT)
    plan = streets.consider(T - 7200.0, *wind(20), 1500.0, SPACING, LAT)
    assert plan.strength == 1.0
    assert streets.plan_at(T - 7000.0) is plan and len(streets.plans) == 2


def test_no_streets_in_xplanes_sky_nor_for_hotspots():
    config = f.FieldConfig(seed=1, day=305, sky=WIDE, streets=streets_of(1.0))
    with pytest.raises(ValueError):
        f.ThermalField(config, LocalFrame(LAT, LON), spots=object())


@pytest.mark.parametrize("lat, lon", [(0.0, 0.0), (-33.4, -70.5), (59.9, 179.99), (-85.0, 10.0), (89.9, -180.0)])
def test_they_hold_anywhere_on_the_globe(lat, lon):
    streets = streets_of(1.0, axis=30.0)
    for k in range(200):
        a, b = streets.place(lat + 0.001 * (k % 14), lon, T, k / 200.0)
        assert math.isfinite(a + b) and abs(a - lat) < 0.1
        wave, share = streets.at(lat, lon, T)
        assert -1.0 <= wave <= 1.0 and 0.0 <= share <= 1.0
