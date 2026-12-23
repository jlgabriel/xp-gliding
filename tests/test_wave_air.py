"""The wave's air from X-Plane's weather (engine/wave_air.py): Scorer's parameter by layer, the
trapped mode by shooting, and the wave that goes up when nothing traps one.

The layered mode is held to stage 1's two-layer root, and to a finite-difference eigenproblem solved
with numpy (tests may use numpy; the plugin does not).
"""

import math

import numpy as np
import pytest

from xp_gliding.engine import wave as wv
from xp_gliding.engine import wave_air as wa

KT = 0.514444
# check_wave.py's wind, test J's classic wave day: from 250 degrees, ft MSL -> kt.
WAVE_DAY = ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50))
# X-Plane 12.4.4's temperatures aloft over Bishop with that weather (ISA), read 2026-12-11.
XP_HEIGHTS = (0.0, 540.1, 988.5, 1948.3, 3010.8, 4206.5, 5572.0, 7182.3, 9160.2, 10362.9, 11887.2,
              13594.1, 16179.4)
XP_TEMPS = (15.0, 11.49, 8.58, 2.34, -4.56, -12.32, -21.19, -31.63, -44.46, -52.25, -56.5, -56.5, -56.5)


def wave_day(scale=1.0):
    return [ft * 0.3048 for ft, _ in WAVE_DAY], [kt * KT * scale for _, kt in WAVE_DAY]


def fd_mode(air, depth_m=20000.0, dz=10.0):
    """The largest trapped k from a finite-difference eigenproblem: -w'' - l^2 w = -k^2 w, w = 0 at the
    ground, a decaying top approximated by a deep domain with w = 0 at its top."""
    z = np.arange(dz, depth_m, dz)
    l2 = np.array([air.l2[max(i for i, b in enumerate(air.bottoms) if b <= zz)] for zz in z])
    n = z.size
    main = 2.0 / dz ** 2 - l2
    off = -np.ones(n - 1) / dz ** 2
    eig = np.linalg.eigvalsh(np.diag(main) + np.diag(off, 1) + np.diag(off, -1))
    k2 = -eig[0]  # the most negative eigenvalue: the largest k^2
    return math.sqrt(k2) if k2 > air.l2[-1] else None


def test_two_layers_give_stage_ones_root():
    for depth, lo, up in ((2500.0, 1e-3, 4e-4), (3000.0, 7.5e-4, 3.8e-4), (2000.0, 1.2e-3, 3e-4)):
        k = wa.layered_mode(wa.two_layers(depth, lo, up))
        k1, _, _ = wv.trapped_mode(lo, up, depth)
        assert k == pytest.approx(k1, rel=1e-6)


def test_the_cut_keeps_two_layers_and_stops_at_the_least_l_above_the_largest():
    air = wa.two_layers(3000.0, 7.5e-4, 3.8e-4)
    assert wa.trapping(air) is air
    cut = wa.trapping(wa.Air([0.0, 1000.0, 2000.0, 3000.0], [9e-7, 4e-7, 1e-7, 6e-7]))
    assert cut.bottoms == [0.0, 1000.0, 2000.0] and cut.l2[-1] == 1e-7


def test_split_layers_change_nothing():
    """The same two layers cut into many thin ones."""
    k1, _, _ = wv.trapped_mode(7.5e-4, 3.8e-4, 3000.0)
    bottoms = [250.0 * i for i in range(40)]
    l2 = [(7.5e-4 if b < 3000.0 else 3.8e-4) ** 2 for b in bottoms]
    assert wa.layered_mode(wa.Air(bottoms, l2)) == pytest.approx(k1, rel=1e-6)


def test_nothing_trapped_when_the_two_layers_trap_nothing():
    assert not wv.trapped(1e-3, 9e-4, 1000.0)
    assert wa.layered_mode(wa.two_layers(1000.0, 1e-3, 9e-4)) is None
    assert wa.layered_mode(wa.Air([0.0, 1000.0], [1e-6, 2e-6])) is None  # l grows with height


def test_the_shape_is_stage_ones_and_peaks_at_one():
    depth, lo, up = 3000.0, 7.5e-4, 3.8e-4
    air = wa.two_layers(depth, lo, up)
    shape = wa.LayeredShape(air, wa.layered_mode(air))
    _, m, mu = wv.trapped_mode(lo, up, depth)
    for z in (100.0, 1500.0, 2900.0, 3200.0, 6000.0, 9000.0):
        assert shape.at(z) == pytest.approx(wv.profile(z, m, mu, depth), abs=2e-3)
    assert max(shape.at(z) for z in range(0, 12000, 10)) == pytest.approx(1.0, abs=1e-3)
    assert shape.at(0.0) == 0.0 and shape.at(-10.0) == 0.0


def test_a_smooth_profile_against_a_finite_difference_eigenproblem():
    """Scorer's parameter falling smoothly with height, as with a wind growing with height."""
    bottoms = [250.0 * i for i in range(48)]
    l2 = [(1.0e-3 / (1.0 + b / 4000.0)) ** 2 for b in bottoms]
    air = wa.Air(bottoms, l2)
    k = wa.layered_mode(air)
    assert k is not None
    assert k == pytest.approx(fd_mode(air), rel=0.01)


def fd_shape(air, k, depth_m=20000.0, dz=10.0):
    """The first mode's vertical shape from the finite-difference eigenproblem, its peak 1, at z."""
    z = np.arange(dz, depth_m, dz)
    l2 = np.array([air.l2[max(i for i, b in enumerate(air.bottoms) if b <= zz)] for zz in z])
    n = z.size
    off = -np.ones(n - 1) / dz ** 2
    vals, vecs = np.linalg.eigh(np.diag(2.0 / dz ** 2 - l2) + np.diag(off, 1) + np.diag(off, -1))
    v = vecs[:, 0]
    v = v / v[np.argmax(np.abs(v))]
    return lambda zz: float(np.interp(zz, z, v))


def test_the_shape_through_layers_where_the_mode_decays():
    """Layers with l < k under the top (the mode past its turning point) carry the mode unscaled:
    the shape against the finite-difference eigenvector (Gemini's audit, 2026-12-11)."""
    bottoms = [250.0 * i for i in range(48)]
    smooth = wa.Air(bottoms, [(1.0e-3 / (1.0 + b / 4000.0)) ** 2 for b in bottoms])
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    heights, speeds = wave_day()
    test_j = wa.trapping(wa.air_from_weather(1250.0, temps, heights, speeds, crest_msl_m=3800.0))
    for air in (smooth, test_j):
        k = wa.layered_mode(air)
        assert any(l2 < k * k for l2 in air.l2[:-1])  # the case: such layers under the top
        shape, exact = wa.LayeredShape(air, k), fd_shape(air, k)
        for z in (500.0, 2000.0, 4000.0, 6000.0, 8000.0, 10000.0):
            assert shape.at(z) == pytest.approx(exact(z), abs=0.02)


def test_a_deep_duct_gives_the_first_mode_not_a_higher_one():
    """Many modes crowd under the largest l in a deep, strongly trapping layer: the bisection on
    Sturm's count still gives the first, the closed form's root (a scan once skipped to the third)."""
    for depth, lo, up in ((8000.0, 8e-3, 3e-4), (6000.0, 5e-3, 2e-4)):
        k1, _, _ = wv.trapped_mode(lo, up, depth)
        assert wa.layered_mode(wa.two_layers(depth, lo, up)) == pytest.approx(k1, rel=1e-6)


def test_x_planes_temperatures_are_all_kept():
    """The tropopause's -56.5 C is data, not X-Plane's -100 for none: with it dropped (a cut at
    -50 C), the air above 9.2 km went isothermal at -44 C and test J's wave was lost."""
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    assert len(temps[0]) == 13 and temps[0][-1] > 16000.0
    assert temps[1][-1] == pytest.approx(216.65)


def test_x_planes_temperatures_give_its_standard_stability():
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    n = math.sqrt(wa.brunt_n2(3000.0, 4000.0, temps))
    assert n == pytest.approx(0.0113, abs=0.0005)  # -6.5 K/km
    assert math.sqrt(wa.brunt_n2(12000.0, 13000.0, temps)) == pytest.approx(0.0210, abs=0.001)  # isothermal
    assert wa.temperature_table((0.0, 1000.0), (15.0, -100.0)) is None  # no data in one layer
    neutral = ([0.0, 2000.0], [300.0, 300.0 - 2000.0 * wa.DRY_LAPSE_K_M])
    assert wa.brunt_n2(0.0, 2000.0, neutral) == wa.MIN_N2


# A steeper wave day: 30 kt at 13000 ft, 60 kt by 18000 ft (10 kt at 5000 ft, in the valley).
STEEP_DAY = ((5000, 10), (13000, 30), (18000, 60))


def profile_of(day, scale=1.0):
    return [ft * 0.3048 for ft, _ in day], [kt * KT * scale for _, kt in day]


def test_test_js_wind_traps_a_wave_in_x_planes_standard_air():
    """Test J's wind (26 kt at 11000 ft to 50 kt at 25000 ft) in X-Plane's standard air traps a wave
    about 13 km long. Recorded the other way on 2026-12-11 morning: X-Plane's temperatures below
    -50 C were taken for no data (Gemini's audit, the same day)."""
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    heights, speeds = wave_day()
    air = wa.trapping(wa.air_from_weather(1250.0, temps, heights, speeds, crest_msl_m=3800.0))
    k = wa.layered_mode(air)
    assert k is not None and 2.0 * math.pi / k == pytest.approx(13100.0, rel=0.05)
    assert k == pytest.approx(fd_mode(air), rel=0.01)


def test_a_jet_weakening_aloft_still_traps_under_it():
    """The wind falling above the jet makes l largest at the column's top: the cut is the deepest dip
    under it, not the least l above the largest (Gemini's audit, 2026-12-11)."""
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    ft = 0.3048
    whole = wa.air_from_weather(1250.0, temps, [13000 * ft, 22000 * ft, 34000 * ft],
                                [35 * KT, 65 * KT, 45 * KT], crest_msl_m=3800.0)
    assert max(range(len(whole.l2)), key=lambda i: whole.l2[i]) == len(whole.l2) - 1
    air = wa.trapping(whole)
    assert air.bottoms[-1] + 1250.0 < 9000.0
    k = wa.layered_mode(air)
    assert k is not None and 2.0 * math.pi / k == pytest.approx(17300.0, rel=0.05)


def test_a_critical_level_ends_the_column():
    """A wind across that dies out or turns back above the crest takes the wave in: the column stops
    under it, with no spurious short wave trapped under a huge l, and the rising wave ends there."""
    temps = wa.isa_table()
    heights = [3800.0, 6000.0, 8000.0]
    for top_ms in (0.5, -10.0):
        air = wa.air_from_weather(1250.0, temps, heights, [15.0, top_ms, 25.0], crest_msl_m=3800.0)
        assert air.ceiling_m is not None and air.bottoms[-1] + 1250.0 < 6000.0
        assert max(air.l2) < (0.011 / 5.0) ** 2  # no layer counted at the floor's 2 m/s
        k = wa.layered_mode(wa.trapping(air))
        assert k is None or 2.0 * math.pi / k > 5000.0
        rising = wa.Rising(air, 5000.0)
        assert rising.at(0.0, air.ceiling_m + 10.0) == 0.0
        assert all(abs(rising.at(x, z)) <= 1.0 + 1e-9 for x in range(-15000, 15001, 1000)
                   for z in range(0, 12000, 250))
    air = wa.air_from_weather(1250.0, temps, heights, [15.0, 20.0, 25.0], crest_msl_m=3800.0)
    assert air.ceiling_m is None


def test_a_trapped_wave_fades_out_under_a_critical_level_as_the_rising_one():
    """The trapped mode's exponential tail went on through a critical level: +2.30 m/s at 8000 m
    with a 7000 m ceiling (ChatGPT's review, 2026-12-11). It fades out over CEILING_FADE_M under
    it, smoothly, to 0 at it, and its peak below stays 1."""
    ft = 0.3048
    day = ((5000, 10), (13000, 30), (18000, 60), (21000, 30), (24000, 0))
    air = wa.air_from_weather(1250.0, wa.isa_table(), [h * ft for h, _ in day], [kt * KT for _, kt in day],
                              crest_msl_m=3800.0)
    assert air.ceiling_m is not None
    cut = wa.trapping(air)
    assert cut.ceiling_m == air.ceiling_m
    shape = wa.LayeredShape(cut, wa.layered_mode(cut))
    c = air.ceiling_m
    zs = [c - wa.CEILING_FADE_M + 10.0 * i for i in range(51)]
    vals = [abs(shape.at(z)) for z in zs]
    assert vals[-1] == 0.0 and shape.at(c + 1000.0) == 0.0
    assert all(a >= b for a, b in zip(vals, vals[1:]))  # down to 0 with no step up
    assert max(abs(b - a) for a, b in zip(vals, vals[1:])) < 0.05  # smooth: no jump
    assert max(abs(shape.at(z)) for z in range(10, int(c), 10)) == pytest.approx(1.0, abs=1e-3)
    rising = wa.Rising(air, 5000.0)
    assert rising.at(0.0, c) == 0.0
    assert abs(rising.at(0.0, c - 50.0)) < 0.05


def test_the_shape_is_normalized_quickly_at_the_trapped_rising_threshold():
    """Near the threshold mu -> 0 and the peak search ran up to 3 / mu above the top: 118 ms in one
    weather change (ChatGPT's review, 2026-12-11). Above the top |w| only decays: the search stops
    there, and the peak stays 1."""
    import time
    ft = 0.3048
    day = ((5000, 10), (13000, 30), (25000, 35.7194))
    air = wa.air_from_weather(1250.0, wa.isa_table(), [h * ft for h, _ in day], [kt * KT for _, kt in day],
                              crest_msl_m=3800.0)
    cut = wa.trapping(air)
    k = wa.layered_mode(cut)
    assert k is not None
    t0 = time.perf_counter()
    shape = wa.LayeredShape(cut, k)
    assert time.perf_counter() - t0 < 0.01
    assert shape.mu < 1e-6
    assert max(abs(shape.at(float(z))) for z in range(10, 30000, 10)) == pytest.approx(1.0, abs=1e-3)


def test_a_steeper_wind_traps_a_wave_near_stage_ones():
    temps = wa.temperature_table(XP_HEIGHTS, XP_TEMPS)
    heights, speeds = profile_of(STEEP_DAY)
    whole = wa.air_from_weather(1250.0, temps, heights, speeds, crest_msl_m=3800.0)
    assert wa.layered_mode(whole) is None  # the tropopause's stable air on top leaks it all
    air = wa.trapping(whole)
    assert air.bottoms[-1] + 1250.0 < 10500.0 < whole.bottoms[-1] + 1250.0
    k = wa.layered_mode(air)
    assert k is not None and 2.0 * math.pi / k == pytest.approx(15000.0, rel=0.1)
    assert k == pytest.approx(fd_mode(air), rel=0.01)
    # The valley's weak wind under the crest counted as it is would make l large there: short bands.
    low = wa.layered_mode(wa.trapping(wa.air_from_weather(1250.0, temps, heights, speeds)))
    assert low is not None and 2.0 * math.pi / low < 0.8 * 2.0 * math.pi / k
    # A stronger wind of the same shape: longer bands (l = N / U smaller everywhere).
    k_strong = wa.layered_mode(wa.trapping(wa.air_from_weather(
        1250.0, temps, heights, [1.2 * u for u in speeds], crest_msl_m=3800.0)))
    assert k_strong is not None and k_strong < k


def test_a_uniform_wind_traps_nothing():
    """The same wind at every height in uniform stability: no layer to trap a wave under."""
    temps = wa.isa_table()
    air = wa.air_from_weather(1250.0, temps, [0.0, 15000.0], [15.0, 15.0], top_msl_m=10000.0)
    assert wa.layered_mode(wa.trapping(air)) is None


def test_the_rising_wave_tilts_upwind_with_height():
    air = wa.Air([0.0], [(0.011 / 20.0) ** 2])  # uniform: vertical wavelength 2 pi U / N
    rising = wa.Rising(air, 5000.0)
    lam_z = 2.0 * math.pi * 20.0 / 0.011
    assert rising.vertical_wavelength_m(1000.0) == pytest.approx(lam_z)
    a = 5000.0
    # At the ground the slope's own lift upwind and sink downwind (dh/dx of the bell).
    assert rising.at(-a, 1.0) > 0.0 > rising.at(a, 1.0)
    # Half a vertical wavelength up, lift downwind of the crest.
    half = 0.5 * lam_z
    xs = [500.0 * i for i in range(-40, 41)]
    best = max(xs, key=lambda x: rising.at(x, half))
    assert best > 0.0 and rising.at(best, half) == pytest.approx(0.65, abs=0.02)
    # Three quarters up, over the crest, its largest anywhere: 1.
    assert rising.at(0.0, 0.75 * lam_z) == pytest.approx(1.0, abs=1e-9)
    assert all(abs(rising.at(x, z)) <= 1.0 + 1e-9 for x in xs for z in range(0, 20000, 500))


# --- the air's stability over the crest (Astra's audit, 2026-12-12) -------------------------------

def lapse_table(k_per_km, t0=300.0, top=11000.0):
    return [0.0, top], [t0, t0 - k_per_km * top / 1000.0]


def test_the_wave_stands_in_stable_air_only():
    crest = 3800.0
    assert wa.stability_share(wa.isa_table(), crest) == 1.0
    assert wa.stability_share(lapse_table(1000.0 * wa.DRY_LAPSE_K_M), crest) == 0.0  # dry adiabatic
    assert wa.stability_share(lapse_table(10.0), crest) == 0.0  # unstable
    assert wa.stability_share(lapse_table(8.0), crest) == 1.0  # weakly stable is enough
    # A mixed layer 1.5 km deep over the crest under an inversion, then the standard lapse: a wave.
    mixed = ([0.0, crest, crest + 1500.0, crest + 1700.0, 11000.0],
             [290.0, 290.0 - 9.8 * crest / 1000.0, 290.0 - 9.8 * (crest + 1500.0) / 1000.0,
              290.0 - 9.8 * (crest + 1500.0) / 1000.0 + 2.0, 290.0 - 9.8 * (crest + 1500.0) / 1000.0 + 2.0
              - 6.5 * (11000.0 - crest - 1700.0) / 1000.0])
    assert wa.stability_share(mixed, crest) > 0.9
    # Without the inversion, the mixed layer 3 km deep and only 1 km of standard air over it: weaker.
    deep = ([0.0, crest + 3000.0, 11000.0],
            [290.0, 290.0 - 9.8 * (crest + 3000.0) / 1000.0, 290.0 - 9.8 * (crest + 3000.0) / 1000.0
             - 6.5 * (11000.0 - crest - 3000.0) / 1000.0])
    assert 0.3 < wa.stability_share(deep, crest) < 0.8


def test_across_the_dry_adiabatic_lapse_the_strength_goes_smoothly():
    lapses = [8.0 + 0.02 * i for i in range(126)]  # 8 to 10.5 K/km
    shares = [wa.stability_share(lapse_table(g), 3800.0) for g in lapses]
    assert shares[0] == 1.0 and shares[-1] == 0.0
    assert all(b <= a for a, b in zip(shares, shares[1:]))
    assert max(a - b for a, b in zip(shares, shares[1:])) < 0.05


def test_no_wave_over_bishops_ground_in_unstable_air():
    """Bishop, 16 m/s all the way up, -10 K/km all the way up: it went up at full strength, -3.1 m/s
    at 2.5 km upwind of the plan's centre. Now none, and the menu says why; the standard
    atmosphere's wave is as it was."""
    from test_wave_terrain import ground_from, profile, surveyed
    from xp_gliding.engine import wave_terrain as wt
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    winds = ([0.0, 4000.0, 8000.0, 11000.0], [16.0] * 4, [0.0] * 4)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground, winds=winds, from_weather=True)
    xs = range(-8000, 8001, 250)
    standard = max(abs(wave.w_at(x, 0.0, 6000.0, 2000.0, 3.0)) for x in xs)
    assert standard > 2.5
    wave.set_air(lapse_table(10.0), *winds, True)
    assert not wave.active and max(abs(wave.w_at(x, 0.0, 6000.0, 2000.0, 3.0)) for x in xs) == 0.0
    assert "not stable" in wave.describe()
    wave.set_air(lapse_table(9.0), *winds, True)  # weakly stable: some
    assert wave.active and 0.0 < wave.stable < 1.0 and "barely stable" in wave.describe()


def test_the_ridges_weather_wave_needs_stable_air_too():
    from xp_gliding.engine import wave as wv
    from test_wave import EVEN, STEEP
    for day in (STEEP, EVEN):
        heights = [ft * 0.3048 for ft, _ in day]
        b = math.radians(250.0)
        east = [-kt * wv.KT_TO_MS * math.sin(b) for _, kt in day]
        north = [-kt * wv.KT_TO_MS * math.cos(b) for _, kt in day]
        wave = wv.Wave(wv.SIERRA_BISHOP)
        wave.set_weather(lapse_table(10.0), heights, east, north)
        assert not wave.active and "not stable" in wave.describe()
        wave.set_weather(None, heights, east, north)
        assert wave.active and wave.stable == 1.0


# --- the shape far up in the decay, and the top of the duct (Neon's audit, 2026-12-23) -----------

def under_an_inversion(warmer_k, jet_ms):
    """The air of a strong inversion at 1500-2250 m under a wind growing to a jet at 10 km."""
    low = 288.15 - 0.0065 * 1500.0
    temps = [0.0, 1500.0, 2250.0, 11000.0], [288.15, low, low + warmer_k, low + warmer_k - 0.0065 * 8750.0]
    return wa.trapping(wa.air_from_weather(0.0, temps, [0.0, 1500.0, 10000.0], [5.5, 5.5, jet_ms]))


@pytest.mark.parametrize("warmer_k, jet_ms", [(4.0, 30.0), (10.0, 50.0), (14.0, 50.0), (18.0, 30.0), (25.0, 30.0)])
def test_the_shape_dies_out_over_the_duct_however_deep_the_air_it_decays_in(warmer_k, jet_ms):
    """Carried up from the ground alone, the rounding grew into sink or a second peak at 10 km."""
    cut = under_an_inversion(warmer_k, jet_ms)
    k = wa.layered_mode(cut)
    shape = wa.LayeredShape(cut, k)
    decay = sum(math.sqrt(-q) * wa.LAYER_M for q in shape.q[:-1] if q < 0.0)
    assert decay > 20.0
    up = [shape.at(z) for z in range(0, int(shape.top_m) + 1000, 50)]
    peak = up.index(max(up))
    assert max(up) == pytest.approx(1.0, abs=0.02) and min(up) >= 0.0
    assert all(a >= b for a, b in zip(up[peak:], up[peak + 1:]))
    assert shape.at(shape.top_m) < 1e-6


def test_the_duct_ends_at_the_turning_point_as_stage_ones_lower_layer_does():
    r = wv.SIERRA_BISHOP
    k, m, mu = wv.trapped_mode(r.l_lower, r.l_upper, r.depth_m)
    shape = wa.LayeredShape(wa.two_layers(r.depth_m, r.l_lower, r.l_upper), k)
    assert shape.duct_m == pytest.approx(r.depth_m, abs=0.5 * wa.LAYER_M)
    heights = [ft * 0.3048 for ft in (5000, 12000, 30000)]
    tops = []
    for aloft in range(600, 700, 5):  # tenths of a knot: X-Plane's weather changing slowly
        wind = [v * 0.514444 for v in (10.0, 25.0, 0.1 * aloft)]
        cut = wa.trapping(wa.air_from_weather(1250.0, wa.isa_table(), heights, wind, crest_msl_m=3800.0))
        shape = wa.LayeredShape(cut, wa.layered_mode(cut))
        assert 0.65 < shape.at(shape.duct_m) < 0.8
        assert shape.top_m > shape.duct_m + 2000.0 and shape.at(shape.top_m) < 0.25  # the lenses' place before
        tops.append(shape.duct_m)
    assert max(abs(a - b) for a, b in zip(tops, tops[1:])) < 25.0  # no hop of a whole layer
