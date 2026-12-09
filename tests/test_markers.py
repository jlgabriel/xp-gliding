import io
import math
import os
import sys

import pytest
from PIL import Image

from xp_gliding.engine import markers as mk
from xp_gliding.engine import updraft
from xp_gliding.engine.field import FieldConfig, ThermalField, height_over_floor
from xp_gliding.engine.geo import LocalFrame

KHOB = (32.6875, -103.2170)
WSTAR, ZI = 3.0, 2000.0
NOON = 19 * 3600.0


@pytest.fixture
def field():
    f = ThermalField(FieldConfig(seed=1, day=306), LocalFrame(*KHOB))
    f.update(NOON, *KHOB)
    return f


def test_core_radii_are_the_ones_the_profile_uses():
    r1, r2 = updraft.core_radii(800.0, ZI, 1.2)
    assert r2 == pytest.approx(updraft.mean_outer_radius(0.4, ZI) * 1.2)
    assert r1 == pytest.approx(updraft.core_ratio(r2) * r2)
    assert updraft.core_radii(0.0, ZI) == (0.0, 0.0)
    assert updraft.core_radii(ZI, ZI) == (0.0, 0.0)


def test_alive_within_matches_a_full_scan(field):
    found = field.alive_within(500.0, -300.0, NOON, 2000.0)
    expected = {th for th in field.alive(NOON) if math.hypot(th.e - 500.0, th.n + 300.0) <= 2000.0}
    assert {th for th, _ in found} == expected and expected
    for th, r in found:
        assert r == pytest.approx(math.hypot(th.e - 500.0, th.n + 300.0))


def test_core_is_the_lift_of_a_lone_thermal(field):
    z = 800.0
    we = field.environment_sink(z, WSTAR, ZI)
    th = field.nearest(0.0, 0.0, NOON, 5000.0)[0]
    core, r1 = mk.core_of(th, z, NOON, WSTAR, ZI, we)
    # Alone in the field, lift_at at its centre is this core.
    lone = ThermalField(field.config, field.frame)
    lone._grid_add(th)
    assert core == pytest.approx(lone.lift_at(th.e, th.n, z, NOON, WSTAR, ZI), abs=1e-9)
    assert r1 > 0.0
    assert mk.core_of(th, z, th.death + 1.0, WSTAR, ZI, we) == (we, 0.0)


def test_selection_respects_the_limits_and_is_deterministic(field):
    params = mk.MarkerParams()
    chosen = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI)
    assert 0 < len(chosen) <= params.max_count
    for m in chosen:
        assert m.distance_m <= params.range_m and m.core_ms >= params.min_core_ms
        assert m.r1_m > 0.0
    scores = [m.core_ms - params.cost_ms_per_m * m.distance_m for m in chosen]
    assert scores == sorted(scores, reverse=True)
    again = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI)
    assert [m.thermal for m in again] == [m.thermal for m in chosen]


def test_nothing_is_marked_outside_the_layer_or_above_the_lift(field):
    assert mk.select_markers(field, 0.0, 0.0, 0.0, NOON, WSTAR, ZI) == []
    assert mk.select_markers(field, 0.0, 0.0, ZI + 1.0, NOON, WSTAR, ZI) == []
    assert mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, 0.0) == []
    assert mk.select_markers(field, 0.0, 0.0, 0.98 * mk.TOP_ZZI * ZI, NOON, WSTAR, ZI) == []


def test_a_shown_marker_is_kept_past_the_limits_for_a_new_one(field):
    params = mk.MarkerParams(max_count=1000)
    near = {m.thermal: m for m in mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI, (),
                                                    params)}
    edge = next(m for m in near.values() if m.distance_m > 2800.0)
    # Move away so that it is 3100 m off: outside range_m, inside keep_range_m.
    dx, dy = edge.thermal.e, edge.thermal.n
    d = math.hypot(dx, dy)
    e, n = -dx / d * (3100.0 - d), -dy / d * (3100.0 - d)
    fresh = mk.select_markers(field, e, n, 800.0, NOON, WSTAR, ZI, (), params)
    assert edge.thermal not in {m.thermal for m in fresh}
    kept = mk.select_markers(field, e, n, 800.0, NOON, WSTAR, ZI, near, params)
    assert edge.thermal in {m.thermal for m in kept}


def test_sticky_ranking_does_not_swap_similar_thermals(field):
    params = mk.MarkerParams(max_count=5)
    first = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI, (), params)
    shown = {m.thermal for m in first}
    # 200 m further on, with the same thermals shown, the same five remain.
    moved = mk.select_markers(field, 200.0, 0.0, 800.0, NOON, WSTAR, ZI, shown, params)
    assert {m.thermal for m in moved} == shown


def test_the_thermal_being_circled_is_not_ranked_out(field):
    all_near = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI, (),
                                 mk.MarkerParams(max_count=1000))
    weakest_close = min((m for m in all_near if m.distance_m <= 500.0), key=lambda m: m.core_ms)
    th = weakest_close.thermal
    # With room for few, the weakest thermal nearby loses its place unless it is shown.
    small = mk.MarkerParams(max_count=3)
    assert th not in {m.thermal for m in mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI,
                                                           (), small)}
    assert th in {m.thermal for m in mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI,
                                                       {th}, small)}
    # Not when it is far away: there the sticky bonus is all it gets.
    d = math.hypot(th.e, th.n)
    far = mk.MarkerParams(max_count=3, protect_m=d / 2.0)
    assert th not in {m.thermal for m in mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI,
                                                           {th}, far)}


def test_marker_goes_when_the_thermal_fades(field):
    params = mk.MarkerParams()
    chosen = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI, (), params)
    th = min(chosen, key=lambda m: m.thermal.death).thermal
    shown = {th}
    assert th in {m.thermal for m in mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI,
                                                       shown, params)}
    late = th.death - 1.0  # the life-cycle envelope is ~0 here
    assert th not in {m.thermal for m in mk.select_markers(field, 0.0, 0.0, 800.0, late, WSTAR, ZI,
                                                           shown, params)}


def test_size_class_is_the_nearest_with_a_margin():
    assert mk.SIZES_M[mk.size_class(38.0)] == 40.0
    assert mk.SIZES_M[mk.size_class(4.0)] == 10.0
    assert mk.SIZES_M[mk.size_class(400.0)] == 112.0
    boundary = 40.0 * math.sqrt(math.sqrt(2.0))  # geometric middle of 40 and 56
    assert mk.SIZES_M[mk.size_class(boundary * 1.02)] == 56.0
    assert mk.SIZES_M[mk.size_class(boundary * 1.02, previous=4)] == 40.0
    assert mk.SIZES_M[mk.size_class(boundary * 1.2, previous=4)] == 56.0


def test_strength_class_has_limits_with_a_margin():
    assert [mk.strength_class(w) for w in (1.5, 2.5, 3.5, 4.5)] == [0, 1, 2, 3]
    assert mk.strength_class(2.05) == 1
    assert mk.strength_class(2.05, previous=0) == 0
    assert mk.strength_class(2.3, previous=0) == 1
    assert mk.strength_class(1.9, previous=1) == 1
    assert mk.strength_class(1.7, previous=1) == 0
    assert mk.strength_class(9.0, previous=3) == 3
    assert mk.strength_class(-1.0, previous=0) == 0


def test_each_ring_height_has_its_own_objects_and_large_keeps_its_names():
    assert list(mk.RING_HEIGHTS_M.items()) == [("large", 6.0), ("medium", 4.0), ("small", 2.0)]
    assert mk.ring_object(4, 1) == mk.ring_object(4, 1, "large") == "ring_r040_s1"
    assert mk.ring_object(4, 1, "medium") == "ring_r040_s1_h4"
    assert mk.ring_object(4, 1, "small") == "ring_r040_s1_h2"
    sets = [set(mk.all_objects(height)) for height in mk.RING_HEIGHTS_M]
    columns = {mk.column_object(s) for s in range(mk.STRENGTH_COUNT)}
    assert all(len(names) == 36 for names in sets)
    assert sets[0] & sets[1] == sets[1] & sets[2] == sets[0] & sets[2] == columns


def test_assets_match_their_generator():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "tools"))
    try:
        import make_marker_objs as gen
    finally:
        sys.path.pop(0)
    files = gen.outputs()
    assert set(os.listdir(gen.OUT_DIR)) == set(files)
    for name, data in files.items():
        with open(os.path.join(gen.OUT_DIR, name), "rb") as f:
            on_disk = f.read()
        if name.endswith(".png"):  # the same pixels: compression depends on the Pillow version
            on_disk, data = (Image.open(io.BytesIO(d)).tobytes() for d in (on_disk, data))
        assert on_disk == data, name
    for strength in range(mk.STRENGTH_COUNT):
        assert mk.column_object(strength) + ".obj" in files
        for size in range(len(mk.SIZES_M)):
            for height, band_m in mk.RING_HEIGHTS_M.items():
                text = files[mk.ring_object(size, strength, height) + ".obj"].decode("ascii")
                ys = {float(line.split()[2]) for line in text.splitlines() if line.startswith("VT ")}
                assert ys == {-0.5 * band_m, 0.5 * band_m}


def test_with_floors_on_the_ground_the_markers_are_the_same(field):
    before = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI)
    for th in field.thermals():
        th.floor_m = 1116.0
    after = mk.select_markers(field, 0.0, 0.0, 800.0, NOON, WSTAR, ZI, ground_m=1116.0)
    assert [(m.thermal, m.core_ms, m.r1_m) for m in after] == [(m.thermal, m.core_ms, m.r1_m) for m in before]
    assert before


def test_a_marker_reads_each_thermal_at_its_own_height(field):
    for th in field.thermals():
        th.floor_m = 500.0
    z, ground = 400.0, 2000.0  # 2400 m MSL: past the top of the lift of these
    assert mk.select_markers(field, 0.0, 0.0, z, NOON, WSTAR, ZI, ground_m=ground) == []
    assert mk.select_markers(field, 0.0, 0.0, z, NOON, WSTAR, ZI)  # by its height AGL there would be some
    for th in field.thermals():
        th.floor_m = 1200.0  # raised clouds: 1200 m of their own height
    raised = mk.select_markers(field, 0.0, 0.0, z, NOON, WSTAR, ZI, ground_m=ground)
    assert raised
    th = raised[0].thermal
    core, r1 = mk.core_of(th, 1200.0, NOON, WSTAR, ZI, field.environment_sink(1200.0, WSTAR, ZI))
    assert raised[0].core_ms == pytest.approx(core) and raised[0].r1_m == pytest.approx(r1)


def test_a_glider_high_over_a_deep_valley_still_gets_markers(field):
    for th in field.thermals():
        th.floor_m = 3000.0
    z, ground = ZI + 200.0, 100.0  # over zi above this ground, and still under the floor
    assert mk.select_markers(field, 0.0, 0.0, z, NOON, WSTAR, ZI) == []
    chosen = mk.select_markers(field, 0.0, 0.0, z, NOON, WSTAR, ZI, ground_m=ground,
                               params=mk.MarkerParams(min_core_ms=-10.0))
    assert chosen
    th = chosen[0].thermal
    zt = height_over_floor(z, ground, 3000.0, field.config.sky.cloud_base_zzi * ZI)
    assert 0.0 < zt < ZI
    core, _ = mk.core_of(th, zt, NOON, WSTAR, ZI, field.environment_sink(zt, WSTAR, ZI))
    assert chosen[0].core_ms == pytest.approx(core)
