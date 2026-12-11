"""The wave over the real terrain (engine/wave_terrain.py), held to the full linear solution.

The oracle is test_wave.py's, for any profile: steady linear two-dimensional flow over h(x) in two
layers, solved in Fourier space, with a little Rayleigh friction to put the trapped waves downwind.
The two profiles in tests/data are SRTM 90 m heights (public domain) every 500 m along a parallel,
fetched from opentopodata.org on 2026-12-11: across the Sierra Nevada at Bishop (37.35 N) and across
the Andes from the Chilean coast range to the Mendoza plain (33.00 S).
"""

import json
import math
import os
import time

import numpy as np
import pytest

from xp_gliding.engine import wave as wv
from xp_gliding.engine import wave_air as wa
from xp_gliding.engine import wave_terrain as wt
from xp_gliding.engine.geo import LocalFrame

U, L_LOWER, L_UPPER, DEPTH = 20.0, 1e-3, 4e-4, 2500.0  # test_wave.py's case (10.9 km)
DATA = os.path.join(os.path.dirname(__file__), "data")


def profile(name):
    with open(os.path.join(DATA, f"profile_{name}.json")) as f:
        return json.load(f)


def full_solution(x, h, z, u=U, l_lower=L_LOWER, l_upper=L_UPPER, depth=DEPTH, friction=2e-5):
    """Linear w (m/s) on the grid x (even spacing) at z above the ground, over the ground h on it."""
    n, dx = x.size, x[1] - x[0]
    k = 2.0 * np.pi * np.fft.fftfreq(n, dx)
    with np.errstate(all="ignore"):
        damp = 1.0 + 1j * friction / np.where(k == 0.0, 1.0, k)
        m = np.sqrt(l_lower ** 2 * damp - k ** 2 + 0j)
        mu = np.sqrt(k ** 2 - l_upper ** 2 * damp + 0j)
        mu = np.where(mu.real < 0.0, -mu, mu)
        h_hat = np.fft.fft(h) * np.exp(-1j * k * x[0])
        w0 = 1j * k * u * h_hat
        s, c = np.sin(m * depth), np.cos(m * depth)
        b = (m * s - mu * c) / (m * c + mu * s)
        if z <= depth:
            w_hat = w0 * (np.cos(m * z) + b * np.sin(m * z))
        else:
            w_hat = w0 * (c + b * s) * np.exp(-mu * (z - depth))
    w_hat = np.nan_to_num(w_hat)
    w_hat[0] = 0.0
    return np.real(np.fft.ifft(w_hat * np.exp(1j * k * x[0])))


def bell(x, centre, h0=300.0, a=2500.0):
    return h0 * a * a / ((x - centre) ** 2 + a * a)


def ours(h, x0, k, xs, z=1500.0, decay_m=0.0):
    """The strip's trapped lift (no decay, unnormalized) times the mode's shape, on xs."""
    strip = wt.Strip(0.0, x0, list(h))
    strip.set_mode(k, decay_m)
    _, m, mu = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    return np.array([strip.trapped_at(x) for x in xs]) * wv.profile(z, m, mu, DEPTH)


@pytest.fixture
def unsaturated(monkeypatch):
    monkeypatch.setattr(wt, "DROP_FULL_M", 1e-6)  # divides by |F|: phase only; set below where sizes count
    return monkeypatch


def test_the_train_over_one_ridge_is_the_full_solutions(monkeypatch):
    """Far downwind the strip's train has the oracle's wavelength and phase: the closed form of stage 1
    comes out of the sum over the slopes."""
    monkeypatch.setattr(wt, "DROP_FULL_M", 1e9)
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    lam = 2 * math.pi / k
    x = np.arange(-200e3, 400e3, 500.0)
    h = bell(x, 0.0)
    exact = full_solution(x, h, 1500.0)
    sel = (x > 2 * lam) & (x < 8 * lam)
    mine = ours(h, x[0], k, x[sel])
    peaks = [xs[1:-1][(w[1:-1] > w[:-2]) & (w[1:-1] > w[2:])] for xs, w in ((x[sel], mine), (x[sel], exact[sel]))]
    assert len(peaks[0]) == len(peaks[1]) >= 5
    assert np.abs(peaks[0] - peaks[1]).max() < 0.05 * lam  # the grid's 500 m; the oracle's friction fades it
    near = (x > 2 * lam) & (x < 4 * lam)
    assert np.corrcoef(ours(h, x[0], k, x[near]), exact[near])[0, 1] > 0.98
    # stage 1's phase: first updraft half a wavelength past the crest
    near = np.arange(0.2 * lam, 0.8 * lam, 50.0)
    w = ours(h, x[0], k, near)
    assert near[np.argmax(w)] == pytest.approx(0.5 * lam, abs=0.03 * lam)


@pytest.mark.parametrize("gap", [0.5, 1.0, 1.25])
def test_two_ridges_add_or_cancel_as_the_full_solution(monkeypatch, gap):
    """Two ridges a whole wavelength apart double the train, half of one cancel it: the ratio of two
    ridges' train to one ridge's, as linear theory has it."""
    monkeypatch.setattr(wt, "DROP_FULL_M", 1e9)
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    lam = 2 * math.pi / k
    x = np.arange(-200e3, 400e3, 500.0)
    one, two = bell(x, 0.0), bell(x, 0.0) + bell(x, -gap * lam)
    sel = (x > 3 * lam) & (x < 5 * lam)
    single = full_solution(x, one, 1500.0)
    # the oracle's friction fades its trains: the strip's decay set to the same
    train = (x > 2 * lam) & (x < 8 * lam)
    peaks = single[train][1:-1][(single[train][1:-1] > single[train][:-2]) & (single[train][1:-1] > single[train][2:])]
    decay_m = lam / -np.mean(np.diff(np.log(peaks)))
    exact = np.abs(full_solution(x, two, 1500.0)[sel]).max() / np.abs(single[sel]).max()
    mine = (np.abs(ours(two, x[0], k, x[sel], decay_m=decay_m)).max()
            / np.abs(ours(one, x[0], k, x[sel], decay_m=decay_m)).max())
    assert mine == pytest.approx(exact, abs=0.05)


def test_the_rising_wave_over_a_bell_is_queneys(monkeypatch):
    """With the slope's full size the bell's own, and no smoothing, the strip's rising wave is stage 2's
    (wave_air.Rising) at every height and place."""
    h0, a = 2000.0, 8000.0
    monkeypatch.setattr(wt, "SLOPE_FULL", h0 / a)
    monkeypatch.setattr(wt, "RISING_SMOOTH_M", 1.0)
    monkeypatch.setattr(wt, "HILBERT_REACH_M", 200e3)
    x = np.arange(-200e3, 200e3, 250.0)
    strip = wt.Strip(0.0, x[0], list(bell(x, 0.0, h0, a)), dx=250.0)
    air = wa.two_layers(3000.0, 7.5e-4, 3.8e-4)
    rising = wa.Rising(air, a)
    for z in (1000.0, 3000.0, 6000.0):
        p = rising.phase(z)
        for xi in (-10e3, -3e3, 0.0, 4e3, 12e3):
            assert strip.rising_at(xi, math.cos(p), math.sin(p)) == pytest.approx(rising.at(xi, z), abs=0.02)


def test_sizes_are_held_at_one():
    x = np.arange(-100e3, 100e3, 500.0)
    strip = wt.Strip(0.0, x[0], list(bell(x, 0.0, 4000.0, 3000.0)))  # steep and tall
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    strip.set_mode(k, 4 * 2 * math.pi / k)
    assert max(math.hypot(a, b) for a, b in zip(strip.trap_re, strip.trap_im)) == pytest.approx(1.0)
    assert max(math.hypot(a, b) for a, b in zip(strip.rise_re, strip.rise_im)) == pytest.approx(1.0)
    flat = wt.Strip(0.0, x[0], [1000.0] * x.size)
    flat.set_mode(k, 50e3)
    assert all(v == 0.0 for v in flat.trap_re + flat.trap_im + flat.rise_re + flat.rise_im)


def test_bishops_profile_puts_the_first_band_where_stage_1_has_it():
    """Across the Sierra at 37.35 N, west wind, stage 1's air: the first band 7-10 km past the crest
    (stage 1: 7.4 km square to the ridge; the parallel crosses it 20 degrees off square), at about the
    pilot's full strength, and the next one a wavelength on."""
    d = profile("bishop_37_35n")
    h = d["heights_m"]
    k, _, _ = wv.trapped_mode(7.5e-4, 3.8e-4, 3000.0)
    lam = 2 * math.pi / k
    strip = wt.Strip(0.0, 0.0, h)
    strip.set_mode(k, wv.DECAY_WAVELENGTHS * lam)
    crest = max(range(len(h)), key=h.__getitem__) * 500.0
    xs = np.arange(crest, crest + 30e3, 100.0)
    v = np.array([strip.trapped_at(x) for x in xs])
    first = xs[np.argmax(v[xs < crest + 15e3])] - crest
    assert 7e3 < first < 10e3
    assert v.max() > 0.9
    second = xs[(xs > crest + first + 0.5 * lam)][np.argmax(v[xs > crest + first + 0.5 * lam])] - crest
    assert second - first == pytest.approx(lam, rel=0.15)


def test_the_andes_make_bands_over_the_mendoza_side():
    """Across the Andes at 33 S with a west wind, bands stand all the way to the Mendoza plain, a
    wavelength apart; upwind over the Chilean central valley the train is weak."""
    d = profile("andes_33_00s")
    h = d["heights_m"]
    k, _, _ = wv.trapped_mode(7.5e-4, 3.8e-4, 5000.0)
    lam = 2 * math.pi / k
    strip = wt.Strip(0.0, 0.0, h)
    strip.set_mode(k, wv.DECAY_WAVELENGTHS * lam)
    crest = max(range(len(h)), key=h.__getitem__) * 500.0
    lee = np.arange(crest + 5e3, crest + 75e3, 250.0)
    v = np.array([strip.trapped_at(x) for x in lee])
    ups = lee[1:-1][(v[1:-1] > v[:-2]) & (v[1:-1] > v[2:]) & (v[1:-1] > 0.3)]
    assert len(ups) >= 3
    assert np.diff(ups).mean() == pytest.approx(lam, rel=0.2)
    valley = np.arange(10e3, 40e3, 250.0)  # the coast range's lee, over Santiago's side
    assert np.abs([strip.trapped_at(x) for x in valley]).max() < 0.5


# --- the plan, the survey and the wave over the probed ground -------------------------------------

def ground_from(prof, lat0, lon0):
    """A ground function from a west-east profile: height by longitude only, None off its ends."""
    h, step, lon1 = prof["heights_m"], prof["lon_step"], prof["lon1"]

    def ground(lat, lon):
        u = (lon - lon1) / step
        if u < 0 or u > len(h) - 1:
            return None
        i = min(int(u), len(h) - 2)
        t = u - i
        return h[i] + t * (h[i + 1] - h[i])
    return ground


WEST = ([1000.0, 3000.0, 6000.0, 9000.0], [14.0, 18.0, 28.0, 30.0], [0.0] * 4)  # to the east, m/s


def surveyed(wave, lat, lon, ground, winds=WEST, temps=None, from_weather=False):
    plan = wave.wants_plan(lat, lon, 1250.0, *winds)
    assert plan is not None
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    wave.set_air(temps, *winds, from_weather)
    wave.advance(wt.HANDOVER_S)  # eased in from no wave
    return plan


def test_a_plan_is_made_and_made_again():
    wave = wt.TerrainWave()
    assert wave.wants_plan(37.35, -118.5, 1250.0, [1000.0, 5000.0], [1.0, 2.0], [0.0, 0.0]) is None  # calm
    plan = wave.wants_plan(37.35, -118.5, 1250.0, *WEST)
    assert plan.bearing_deg == pytest.approx(90.0, abs=0.1)
    assert plan.probes() == 11 * 201
    lat, lon = plan.latlon(wt.STRIPS_SIDE, 0)
    assert lon < -118.5 and lat == pytest.approx(37.35, abs=1e-6)  # the first probe upwind (west)
    wave.plan = plan
    assert wave.wants_plan(37.36, -118.5, 1250.0, *WEST) is None
    assert wave.wants_plan(37.35, -118.4, 1250.0, *WEST) is not None  # 8.9 km east
    turned = (WEST[0], [14.0, 18.0, 28.0, 30.0], [4.0, 5.0, 8.0, 9.0])  # 16 degrees
    assert wave.wants_plan(37.35, -118.5, 1250.0, *turned) is not None


def test_the_survey_builds_one_strip_a_call_at_most():
    plan = wt.Plan(1, 37.35, -118.5, 1.0, 0.0)
    survey = wt.Survey(plan)
    calls = 0
    while not survey.step(lambda lat, lon: 2000.0, 10000):
        calls += 1
        assert len(survey.strips) == calls
    assert len(survey.strips) == 11 and survey.done


def test_gaps_in_the_ground_are_filled():
    assert wt.fill_gaps([None, 5.0, None, None, 8.0, None]) == [5.0, 5.0, 5.0, 8.0, 8.0, 8.0]
    assert wt.fill_gaps([None, None]) is None
    strip = wt.Strip(0.0, 0.0, [None] * 50)
    assert not strip.valid
    wave = wt.TerrainWave()
    plan = wt.Plan(1, 0.0, 0.0, 1.0, 0.0)
    wave.set_terrain(plan, [strip])
    assert wave.plan is None  # nothing probed: no terrain


def test_the_wave_over_bishops_ground():
    """The whole chain over Bishop's profile, west wind, stage 1's air with this crest: a trapped wave,
    its first band 7-10 km past the crest at the pilot's strength aloft, none upwind, X-Plane's slope
    left alone near the ground, and the band marks on it."""
    prof = profile("bishop_37_35n")
    ground = ground_from(prof, 37.35, -118.5)
    wave = wt.TerrainWave()
    plan = surveyed(wave, 37.35, -118.6, ground)
    assert wave.kind == "trapped" and wave.active
    assert wave.crest_msl_m == pytest.approx(3750.0, abs=150.0)
    assert 1000.0 < wave.ref_msl_m < 1500.0
    assert "trapped wave" in wave.describe()
    crest_lon = prof["lon1"] + max(range(len(prof["heights_m"])), key=prof["heights_m"].__getitem__) * prof["lon_step"]
    crest_x, _ = wave.position(37.35, crest_lon)
    xs = np.arange(crest_x, crest_x + 15e3, 100.0)
    w = [wave.w_at(x, 0.0, 4500.0, 2000.0, 3.0) for x in xs]
    first = xs[int(np.argmax(w))] - crest_x
    assert 7e3 < first < 10e3
    assert max(w) == pytest.approx(3.0 * max(wv.profile(z, wave.m, wave.mu, wave.depth_m) for z in [3250.0]),
                                   rel=0.15)
    assert wave.w_at(crest_x - 20e3, 0.0, 4500.0, 2000.0, 3.0) == pytest.approx(0.0, abs=0.6)
    assert wave.w_at(crest_x + first, 0.0, 4500.0, 0.0, 3.0) == 0.0  # at the ground X-Plane's slope rules
    marks = wave.band_marks(0.0, 4500.0, 3.0, crest_x + 5e3)
    assert marks
    xs_marked = {round((me * plan.down_e + mn * plan.down_n - crest_x) / 1000.0) for _, me, mn, _ in marks}
    assert any(7 <= x <= 10 for x in xs_marked)
    assert all(w >= wv.BAND_MARK_MIN_MS for *_, w in marks)


def test_across_the_strips_the_lift_is_interpolated_and_fades_past_them():
    prof = profile("bishop_37_35n")
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground_from(prof, 37.35, -118.5))
    x = 0.0
    xs = np.arange(-10e3, 20e3, 500.0)
    best = xs[int(np.argmax([wave.w_at(v, 0.0, 4500.0, 2000.0, 3.0) for v in xs]))]
    inside = wave.w_at(best, 1250.0, 4500.0, 2000.0, 3.0)  # half-way between two strips of the same ground
    assert inside == pytest.approx(wave.w_at(best, 0.0, 4500.0, 2000.0, 3.0), rel=1e-9)
    edge = wt.STRIPS_SIDE * wt.STRIP_SPACING_M
    assert wave.w_at(best, edge + 0.5 * wt.STRIP_SPACING_M, 4500.0, 2000.0, 3.0) == pytest.approx(0.5 * inside, rel=1e-9)
    assert wave.w_at(best, edge + wt.STRIP_SPACING_M, 4500.0, 2000.0, 3.0) == 0.0
    assert wave.w_at(x + wt.DOWNWIND_M + 1.0, 0.0, 4500.0, 2000.0, 3.0) == 0.0


def test_an_east_wind_puts_the_wave_on_the_west_side():
    prof = profile("bishop_37_35n")
    east = (WEST[0], [-v for v in WEST[1]], WEST[2])
    wave = wt.TerrainWave()
    plan = surveyed(wave, 37.35, -118.85, ground_from(prof, 37.35, -118.5), winds=east)
    assert plan.bearing_deg == pytest.approx(270.0, abs=0.1)
    crest_lon = prof["lon1"] + max(range(len(prof["heights_m"])), key=prof["heights_m"].__getitem__) * prof["lon_step"]
    crest_x, _ = wave.position(37.35, crest_lon)
    xs = np.arange(crest_x + 3e3, crest_x + 15e3, 200.0)  # downwind: west of the crest
    assert max(wave.w_at(x, 0.0, 5000.0, 2000.0, 3.0) for x in xs) > 1.0


def test_the_air_from_the_weather_and_the_rising_wave():
    """From X-Plane's weather: steady 30 kt above the crest traps nothing over Bishop's ground (stage
    2's EVEN), so the wave goes up over it; a wind growing with height traps one."""
    prof = profile("bishop_37_35n")
    ground = ground_from(prof, 37.35, -118.5)
    even = ([1000.0, 4000.0, 8000.0, 11000.0], [15.4] * 4, [0.0] * 4)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground, winds=even, from_weather=True)
    assert wave.kind == "rising" and wave.active
    assert wave.share == pytest.approx(1.0, abs=0.05)
    xs = np.arange(-30e3, 15e3, 250.0)
    best = max(wave.w_at(x, 0.0, 7000.0, 3000.0, 3.0) for x in xs)
    assert 1.0 < best <= 3.0 * wt.MAX_SHARE
    steep = ([1500.0, 4000.0, 6000.0, 9000.0], [10.0, 15.0, 27.0, 33.0], [0.0] * 4)
    wave.set_air(None, *steep, True)
    assert wave.kind == "trapped" and 8e3 < wave.wavelength_m < 25e3


def test_no_terrain_no_wave_and_words():
    wave = wt.TerrainWave()
    wave.set_air(None, *WEST, False)
    assert not wave.active and wave.w_at(0.0, 0.0, 4000.0, 2000.0, 3.0) == 0.0
    assert wave.describe() == "probing the ground"
    assert wave.band_marks(0.0, 4000.0, 3.0) == []


def test_costs():
    """A strip built in well under a frame's time budget for a rare event; a sample in microseconds."""
    prof = profile("andes_33_00s")
    h = prof["heights_m"][:201]
    t0 = time.perf_counter()
    strip = wt.Strip(0.0, 0.0, h)
    strip.set_mode(5e-4, 50e3)
    assert time.perf_counter() - t0 < 0.03
    wave = wt.TerrainWave()
    surveyed(wave, -33.0, -69.9, ground_from(prof, -33.0, -69.9))
    t0 = time.perf_counter()
    for i in range(1000):
        wave.w_at(i * 10.0, 300.0, 5000.0, 2000.0, 3.0)
    assert (time.perf_counter() - t0) / 1000 < 50e-6


def test_a_new_plan_takes_over_smoothly():
    """The plan made again 9 km on: right after, the lift at a place is the old plan's; after
    HANDOVER_S the new one's; between, between (sim 2026-12-11: a step of 1.3 m/s at the swap)."""
    prof = profile("bishop_37_35n")
    ground = ground_from(prof, 37.35, -118.5)
    wave = wt.TerrainWave()
    first = surveyed(wave, 37.35, -118.6, ground)
    lat, lon = 37.35, -118.50
    x, s = wave.position(lat, lon)
    w_old = wave.w_at(x, s, 4500.0, 2000.0, 3.0)
    plan = wave.wants_plan(lat, lon, 1250.0, *WEST)
    assert plan is not None and plan.plan_id != first.plan_id
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    x, s = wave.position(lat, lon)
    assert wave.w_at(x, s, 4500.0, 2000.0, 3.0) == pytest.approx(w_old, abs=1e-6)
    wave.advance(0.5 * wt.HANDOVER_S)
    mid = wave.w_at(x, s, 4500.0, 2000.0, 3.0)
    wave.advance(0.5 * wt.HANDOVER_S)
    assert wave.previous is None
    w_new = wave.w_at(x, s, 4500.0, 2000.0, 3.0)
    assert mid == pytest.approx(0.5 * (w_old + w_new), abs=1e-6)


def test_the_first_plan_eases_in_from_no_wave():
    prof = profile("bishop_37_35n")
    ground = ground_from(prof, 37.35, -118.5)
    wave = wt.TerrainWave()
    wave.set_air(None, *WEST, False)
    plan = wave.wants_plan(37.35, -118.6, 1250.0, *WEST)
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    x = max((v * 500.0 for v in range(-20, 40)), key=lambda v: wave._w_at(v, 0.0, 4500.0, 2000.0, 3.0))
    full = wave._w_at(x, 0.0, 4500.0, 2000.0, 3.0)
    assert full > 1.0 and wave.w_at(x, 0.0, 4500.0, 2000.0, 3.0) == 0.0
    wave.advance(0.25 * wt.HANDOVER_S)
    assert wave.w_at(x, 0.0, 4500.0, 2000.0, 3.0) == pytest.approx(0.25 * full)
    wave.advance(wt.HANDOVER_S)
    assert wave.previous is None and wave.w_at(x, 0.0, 4500.0, 2000.0, 3.0) == full


def test_the_reference_level_is_the_ground_near_the_glider():
    """A deep valley 60 km upwind is not the lee's reference (sim 2026-12-11: the San Joaquin side's
    foothills gave 759 m over the Owens Valley's 1250)."""
    def ground(lat, lon):
        e = (lon + 118.5) * 88500.0
        return 200.0 if e < -55e3 else 1250.0 + 2500.0 * 5000.0 ** 2 / ((e + 10e3) ** 2 + 5000.0 ** 2)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.5, ground)
    assert 1250.0 <= wave.ref_msl_m < 1450.0  # the valley's, a little of the ridge's foot in it
    assert wave.crest_msl_m == pytest.approx(3750.0, abs=60.0)
