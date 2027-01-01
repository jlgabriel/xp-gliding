"""The wave over the real terrain (engine/wave_terrain.py), held to the full linear solution.

The oracle is test_wave.py's, for any profile: steady linear two-dimensional flow over h(x) in two
layers, solved in Fourier space, with a little Rayleigh friction to put the trapped waves downwind.
The two profiles in tests/data are SRTM 90 m heights (public domain) every 500 m along a parallel,
fetched from opentopodata.org on 2026-12-11: across the Sierra Nevada at Bishop (37.35 N) and across
the Andes from the Chilean coast range to the Mendoza plain (33.00 S).
grid_bishop.json is the same data on a 1 km grid around Bishop (37.0-37.75 N, 119.4-117.7 W),
fetched the same night.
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


def test_the_andes_make_bands_over_the_mendoza_side(monkeypatch):
    """Across the Andes at 33 S with a west wind, bands stand all the way to the Mendoza plain, a
    wavelength apart; upwind over the Chilean central valley the train is weak."""
    # One profile on every strip: no spread sideways, so its trains keep their two-dimensional size,
    # about 1.7 times the spread trains over the real ground the size is set for.
    monkeypatch.setattr(wt, "DROP_FULL_M", 1500.0)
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
    assert wt.fill_gaps([None, 5.0, None, None, 8.0, None]) == [5.0, 5.0, 6.0, 7.0, 8.0, 8.0]
    assert wt.fill_gaps([None, None]) is None
    strip = wt.Strip(0.0, 0.0, [None] * 50)
    assert not strip.valid
    wave = wt.TerrainWave()
    plan = wt.Plan(1, 0.0, 0.0, 1.0, 0.0)
    wave.set_terrain(plan, [strip])
    assert wave.plan is None  # nothing probed: no terrain


def test_the_wave_over_bishops_ground(monkeypatch):
    """The whole chain over Bishop's profile, west wind, stage 1's air with this crest: a trapped wave,
    its first band 7-10 km past the crest at the pilot's strength aloft, none upwind, X-Plane's slope
    left alone near the ground, and the band marks on it."""
    # One profile on every strip: no spread sideways, so its trains keep their two-dimensional size,
    # about 1.7 times the spread trains over the real ground the size is set for.
    monkeypatch.setattr(wt, "DROP_FULL_M", 1500.0)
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
    assert 1.0 < best <= 3.0 * wv.MAX_SHARE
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


def test_trains_spread_sideways_so_bands_run_straighter():
    """A ridge whose crest zigzags 3 km from strip to strip (strips 2.5 km apart): each strip on its
    own puts the second band's peak where its own ridge says, zigzagging with it; spread sideways, the
    peaks fall nearer a straight line, more so farther downwind. A ground the same on every strip is
    left as it was, edges included."""
    x = np.arange(-80e3, 20e3 + 1.0, 500.0)
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    lam = 2 * math.pi / k
    decay = wv.DECAY_WAVELENGTHS * lam

    def strips(shift):
        return [wt.Strip((j - 5) * wt.STRIP_SPACING_M, x[0], list(1000.0 + bell(x, -50e3 + shift(j), 1500.0)))
                for j in range(11)]

    def peaks(ss, band):
        out = []
        for s in ss:
            xs = np.arange(-50e3 + (band - 0.5) * lam, -50e3 + (band + 1.5) * lam + 6e3, 50.0)
            out.append(xs[int(np.argmax([s.trapped_at(v) for v in xs]))])
        return np.array(out)

    zig = lambda j: 3000.0 if j % 2 else 0.0  # noqa: E731
    alone, spread = strips(zig), strips(zig)
    wt.set_trains(alone, k, decay, spread=0.0)
    wt.set_trains(spread, k, decay)
    for band, gain in ((1, 0.8), (2, 0.6)):
        a, b = peaks(alone, band), peaks(spread, band)
        assert np.abs(np.diff(a)).max() == pytest.approx(3000.0, abs=300.0)
        assert np.abs(np.diff(b[2:-2])).max() < gain * 3000.0
    assert np.abs(np.diff(peaks(spread, 2)[2:-2])).max() < np.abs(np.diff(peaks(spread, 1)[2:-2])).max()
    same, one = strips(lambda j: 0.0), wt.Strip(0.0, x[0], list(1000.0 + bell(x, -50e3, 1500.0)))
    wt.set_trains(same, k, decay)
    one.set_mode(k, decay)
    for s in same:
        assert s.trap_re == pytest.approx(one.trap_re, abs=1e-12)
        assert s.trap_im == pytest.approx(one.trap_im, abs=1e-12)


def grid_ground(name):
    """A ground function from a grid in tests/data: bilinear, None off it."""
    with open(os.path.join(DATA, f"grid_{name}.json")) as f:
        g = json.load(f)
    h = np.array(g["heights_m"], float).reshape(g["rows"], g["cols"])

    def ground(lat, lon):
        u, v = (lat - g["lat0"]) / g["lat_step"], (lon - g["lon0"]) / g["lon_step"]
        if u < 0 or v < 0 or u > g["rows"] - 1 or v > g["cols"] - 1:
            return None
        i, j = min(int(u), g["rows"] - 2), min(int(v), g["cols"] - 2)
        a, b = u - i, v - j
        return float((1 - a) * ((1 - b) * h[i, j] + b * h[i, j + 1]) + a * ((1 - b) * h[i + 1, j] + b * h[i + 1, j + 1]))
    return ground


def test_bishops_main_band_runs_straight_over_the_real_ground():
    """Hand flight 2026-12-11: the band marks over the terrain zigzagged across the strips. Over the
    SRTM grid around Bishop (tests/data/grid_bishop.json, 1 km), test J's wind from 250 at 4500 m,
    the main band past the Sierra's east face: its marks within 0.5 km of a straight line, no two
    neighbours more than 1.5 km apart along the wind, and the pilot's strength in it."""
    ground = grid_ground("bishop")
    to = math.radians(70.0)
    kt = [10, 18, 26, 32, 38, 44, 50]
    winds = ([ft * 0.3048 for ft in (5000, 8000, 11000, 13000, 16000, 20000, 25000)],
             [v * 0.514444 * math.sin(to) for v in kt], [v * 0.514444 * math.cos(to) for v in kt])
    for lat, lon in ((37.35, -118.45), (37.42, -118.40)):
        wave = wt.TerrainWave()
        plan = surveyed(wave, lat, lon, ground, winds=winds)
        assert wave.kind == "trapped"
        marks = [(me * plan.down_e + mn * plan.down_n, me * plan.axis_e + mn * plan.axis_n, w)
                 for _, me, mn, w in wave.band_marks(0.0, 4500.0, 3.0, 0.0)]
        band = sorted((s, x, w) for x, s, w in marks if -8e3 < x < 4e3)
        assert len(band) == 2 * wt.BAND_SIDE_STRIPS + 1  # one on every strip near the glider
        s, x, w = (np.array(c) for c in zip(*band))
        assert np.abs(x - np.polyval(np.polyfit(s, x, 1), s)).max() < 500.0
        assert np.abs(np.diff(x)).max() < 1500.0
        assert w.max() > 2.0


def test_trapped_bands_are_marked_only_past_the_ranges_face():
    """Hand flight 2026-12-12: the marks over the Sierra's high ground, upwind of its east face, were
    taken for thermal columns. Over the Bishop grid, wind from 250 at 4500 m: no mark over the range
    (every one past its strip's face, LEE_SHARE of the way down from its highest ground to the
    valleys'), none over the high plateau 17-24 km upwind that was marked before; the lift there is
    left as it was."""
    ground = grid_ground("bishop")
    to = math.radians(70.0)
    kt = [10, 18, 26, 32, 38, 44, 50]
    winds = ([ft * 0.3048 for ft in (5000, 8000, 11000, 13000, 16000, 20000, 25000)],
             [v * 0.514444 * math.sin(to) for v in kt], [v * 0.514444 * math.cos(to) for v in kt])
    wave = wt.TerrainWave()
    plan = surveyed(wave, 37.35, -118.45, ground, winds=winds)
    marks = wave.band_marks(0.0, 4500.0, 3.0, 0.0)
    assert marks
    for (_, j, i), me, mn, _ in marks:
        strip = wave.strips[j]
        top = strip.h_trap[strip.crest_i]
        assert i >= strip.lee_i > strip.crest_i
        assert strip.h_trap[strip.lee_i] <= wave.ref_msl_m + wt.LEE_SHARE * (top - wave.ref_msl_m)
        assert me * plan.down_e + mn * plan.down_n > -16e3
    plateau = np.arange(-24e3, -16e3, 250.0)
    lift = [wave.w_at(x, 0.0, 4500.0, 3000.0, 3.0) for x in plateau]  # over the plateau: still the wave's
    for strip in wave.strips:
        strip.lee_i = None
    assert max(lift) > 1.5 and lift == [wave.w_at(x, 0.0, 4500.0, 3000.0, 3.0) for x in plateau]


# --- a change of air (Astra's audit, 2026-12-12) -------------------------------------------------

def uniform(ms):
    return [0.0, 4000.0, 8000.0, 11000.0], [ms] * 4, [0.0] * 4


def test_the_wave_stands_from_the_wind_as_read_crossed_either_way():
    """7.72 and 7.70 m/s were one key (rounded to 0.1): from 7.72, 7.70 kept a wave under 15 kt."""
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground, winds=uniform(7.72))
    assert wave.active
    wave.set_air(None, *uniform(7.70), False)
    assert not wave.active and wave.across_ms < wv.MIN_ACROSS_MS
    wave.set_air(None, *uniform(7.72), False)
    assert wave.active


def test_a_snapshot_keeps_its_trains_when_the_air_changes_them():
    """The next air writes new trains on the strips (`set_trains`): the wave eased out keeps its own."""
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground)
    xs = [x * 500.0 for x in range(-10, 40)]
    before = [wave.w_at(x, 0.0, 4500.0, 2000.0, 3.0) for x in xs]
    old = wave.snapshot()
    steep = ([1500.0, 4000.0, 6000.0, 9000.0], [10.0, 15.0, 27.0, 33.0], [0.0] * 4)
    sig = wave.signature()
    wave.set_air(None, *steep, True)
    assert wave.signature() != sig and wave.k != old.k
    assert [old.w_at(x, 0.0, 4500.0, 2000.0, 3.0) for x in xs] == before


def test_over_the_terrain_the_wind_crossing_15_kt_has_no_step():
    from xp_gliding.adapter import aircraft, config
    from xp_gliding.adapter.core import AircraftState, Injection, Injector
    inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "wave_terrain": True}),
                    aircraft.DEFAULT_GEOMETRY)
    strong = ((1000.0, 3000.0, 6000.0, 9000.0), (27.0, 35.0, 54.0, 58.0), (270.0,) * 4)  # WEST in kt
    weak = ((1000.0, 3000.0, 6000.0, 9000.0), (8.0, 10.0, 13.0, 15.0), (270.0,) * 4)
    inj_.wave_update(*strong)
    wave = inj_.terrain_wave
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    plan = wave.wants_plan(37.35, -118.6, 1250.0, *uniform(14.0))
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    inj_.advance_wave(wt.HANDOVER_S)
    x = max((v * 500.0 for v in range(-20, 40)), key=lambda v: wave.w_at(v, 0.0, 4500.0, 2000.0, 3.0))
    s = AircraftState()
    s.lat, s.lon = wave.frame.to_latlon(x * wave.down_e, x * wave.down_n)
    s.msl_m, s.agl_m, s.tas_ms, s.psi_deg, s.mass_kg, s.rho = 4500.0, 2000.0, 28.0, 0.0, 541.0, 0.8
    s.sky_t_s, s.day = 20 * 3600.0, 340
    inj_.carry(s)
    inj_.slow_update(s)
    before = inj_.step(s, Injection()).w_centre
    assert before > 1.0
    inj_.wave_update(*weak)
    assert not wave.active
    assert inj_.step(s, Injection()).w_centre == pytest.approx(before, abs=0.01)
    lifts = [before]
    for _ in range(int(wv.AIR_HANDOVER_S * 60)):
        inj_.advance_wave(1.0 / 60.0)
        lifts.append(inj_.step(s, Injection()).w_centre)
    assert lifts[-1] == 0.0 and not inj_.wave_lifts
    assert max(abs(b - a) for a, b in zip(lifts, lifts[1:])) < 1.0 / 60.0


def test_a_new_plan_while_the_old_one_still_takes_over_has_no_step():
    """Plans 9 km apart in quick succession (a turning wind): the second starts from the lift as it
    is, the first handover frozen in it."""
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.6, ground)
    lat, lon = 37.35, -118.50
    for step in range(2):
        plan = wt.Plan(wave.next_plan_id, lat, lon - 0.05 * step, 1.0, 0.0)
        wave.next_plan_id += 1
        survey = wt.Survey(plan)
        while not survey.step(ground, 500):
            pass
        x, s = wave.position(lat, lon)
        now = wave.w_at(x, s, 4500.0, 2000.0, 3.0)
        wave.set_terrain(plan, survey.strips)
        x, s = wave.position(lat, lon)
        assert wave.w_at(x, s, 4500.0, 2000.0, 3.0) == pytest.approx(now, abs=1e-6)
        wave.advance(0.4 * wt.HANDOVER_S)


def test_the_survey_counts_the_probes_left():
    plan = wt.Plan(1, 37.35, -118.5, 1.0, 0.0)
    survey = wt.Survey(plan)
    survey.step(lambda lat, lon: 2000.0, 40)
    assert survey.left == plan.probes() - 40


def test_a_long_gap_between_two_plateaus_makes_no_full_band():
    """2500 m, 39 probes (19.5 km) with no ground, then 1000 m: the gap was filled with a step in its
    middle, and the train behind it reached 0.9997 of the full wave. A measured drop as large, for
    comparison, makes the full wave."""
    gap = wt.Strip(0.0, -80000.0, [2500.0] * 140 + [None] * 39 + [1000.0] * 22)
    gap.set_mode(2.0 * math.pi / 12000.0, 48000.0)
    measured = wt.Strip(0.0, -80000.0, [2500.0] * 159 + [1000.0] * 42)
    measured.set_mode(2.0 * math.pi / 12000.0, 48000.0)
    xs = range(0, 8001, 100)
    assert gap.valid
    assert max(abs(measured.trapped_at(x)) for x in xs) > 0.99
    assert max(abs(gap.trapped_at(x)) for x in xs) < 0.4


# --- band marks show the lift met there (Astra's review of 2.9) -------------------------------------

def j_winds():
    to = math.radians(70.0)
    kt = [10, 18, 26, 32, 38, 44, 50]
    return ([ft * 0.3048 for ft in (5000, 8000, 11000, 13000, 16000, 20000, 25000)],
            [v * 0.514444 * math.sin(to) for v in kt], [v * 0.514444 * math.cos(to) for v in kt])


def check_felt(wave, marks, msl_m, ground=None):
    """Every mark's strength is the wave's lift there, at its height over the probed ground, at least
    the least marked; over the ground's own grid when given."""
    for (_, j, _), me, mn, w in marks:
        strip = wave.strips[j]
        x, s = me * wave.down_e + mn * wave.down_n, me * wave.axis_e + mn * wave.axis_n
        assert s == pytest.approx(strip.offset_m, abs=1e-6)
        agl = msl_m - strip.ground_at(x)
        assert w >= wv.BAND_MARK_MIN_MS
        assert w == pytest.approx(wave.w_at(x, s, msl_m, agl, 3.0), abs=1e-9)
        if ground is not None:
            assert msl_m - ground(*wave.frame.to_latlon(me, mn)) > 0.0


def test_band_marks_show_the_lift_met_there_near_the_ground():
    """Astra's review of 2.9: the marks were the wave aloft, the fade into X-Plane's own lift near the
    ground left out; at 2000 m over Bishop 8 of 11 lifted under 0.5 m/s, 4 of them under the ground,
    and one 58 m over it at 2500 m showed 1.94 m/s where the glider met 0.015. Now each is the lift
    there, none under the ground or weak; high up, where the fade is nothing, the same marks."""
    ground = grid_ground("bishop")
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.45, ground, winds=j_winds())
    for msl in (2000.0, 2500.0, 3000.0, 4500.0):
        check_felt(wave, wave.band_marks(0.0, msl, 3.0, 0.0), msl, ground)
    high = wave.band_marks(0.0, 4500.0, 3.0, 0.0)
    assert len(high) >= 2 * wt.BAND_SIDE_STRIPS + 1


def test_band_marks_follow_the_first_plan_easing_in():
    """At 0, 1, 5 and 10 s of the first plan the marks are the lift as it eases in from none: none at
    once, then where the eased lift reaches the least marked, all of them by the end."""
    ground = grid_ground("bishop")
    wave = wt.TerrainWave()
    winds = j_winds()
    plan = wave.wants_plan(37.35, -118.45, 1250.0, *winds)
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    wave.set_air(None, *winds, False)
    counts, t = [], 0.0
    for second in (0.0, 1.0, 5.0, 10.0):
        wave.advance(second - t)
        t = second
        marks = wave.band_marks(0.0, 4500.0, 3.0, 0.0)
        check_felt(wave, marks, 4500.0)
        counts.append(len(marks))
    assert counts[0] == 0 and counts == sorted(counts) and counts[-1] >= 2 * wt.BAND_SIDE_STRIPS + 1


def test_band_marks_are_the_lift_the_injector_applies_through_a_change_of_air():
    """A change of wind eases the old wave out over AIR_HANDOVER_S (`Handover`): each mark's strength
    is then the lift the injector puts on a glider at the mark, and asking for the marks changes
    nothing it applies."""
    from xp_gliding.adapter import aircraft, config
    from xp_gliding.adapter.core import AircraftState, Injection, Injector
    from xp_gliding.engine.overview import wave_bands
    inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "wave_terrain": True,
                                     "wave_weather": True}), aircraft.DEFAULT_GEOMETRY)
    isa = ((0.0, 988.5, 1948.3, 3010.8, 4206.5, 5572.0, 7182.3, 9160.2, 11887.2),
           (15.0, 8.58, 2.34, -4.56, -12.32, -21.19, -31.63, -44.46, -56.5))
    heights = (1500.0, 2400.0, 3400.0, 4000.0, 4900.0, 6100.0, 7600.0)
    j = ((10.0, 18.0, 26.0, 32.0, 38.0, 44.0, 50.0), (250.0,) * 7)
    turned = ((14.0, 24.0, 34.0, 40.0, 46.0, 52.0, 60.0), (262.0,) * 7)
    inj_.wave_update(heights, *j, isa)
    wave = inj_.terrain_wave
    ground = grid_ground("bishop")
    plan = wave.wants_plan(37.35, -118.45, 1250.0, *j_winds())
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    inj_.advance_wave(wt.HANDOVER_S)
    inj_.wave_update(heights, *turned, isa)
    assert inj_.wave_handover.levels and wave.active
    inj_.advance_wave(0.4 * wv.AIR_HANDOVER_S)
    lat, lon = plan.lat, plan.lon
    marks = wv.felt_marks(wave, inj_.wave_handover, lat, lon, 4500.0, 3.0)
    assert marks and len(wave_bands(wave, lat, lon, 4500.0, 3.0, inj_.wave_handover)) == len(marks)
    s = AircraftState()
    s.msl_m, s.tas_ms, s.psi_deg, s.mass_kg, s.rho = 4500.0, 28.0, 0.0, 541.0, 0.8
    s.sky_t_s, s.day = 20 * 3600.0, 340
    for _, me, mn, w in marks:
        s.lat, s.lon = wave.frame.to_latlon(me, mn)
        s.agl_m = 4500.0 - wave.ground_msl_m(me, mn)
        inj_.carry(s)
        inj_.slow_update(s)
        inj_.step(s, Injection())
        assert inj_.wave_w_ms == pytest.approx(w, abs=0.02)
        wv.felt_marks(wave, inj_.wave_handover, s.lat, s.lon, 4500.0, 3.0)
        again = Injection()
        inj_.step(s, again)
        assert inj_.wave_w_ms == pytest.approx(w, abs=0.02)


def test_with_no_plan_the_words_say_why():
    """Astra's review of 2.9: at 0, 3 and 7 kt the menu said "probing the ground" with nothing probed.
    3, then 8, then 16 kt without a new flight: too weak to survey, then probing, then the wave."""
    ground = ground_from(profile("bishop_37_35n"), 37.35, -118.5)
    wave = wt.TerrainWave()
    for kt in (0.0, 3.0, 7.0):
        winds = uniform(kt * wv.KT_TO_MS)
        assert wave.wants_plan(37.35, -118.6, 1250.0, *winds) is None
        wave.set_air(None, *winds, False)
        assert "too weak to survey the ground" in wave.describe()
    winds = uniform(8.0 * wv.KT_TO_MS)
    plan = wave.wants_plan(37.35, -118.6, 1250.0, *winds)
    assert plan is not None and wave.describe() == "probing the ground"
    empty = wt.Survey(plan)
    while not empty.step(lambda lat, lon: None, 500):
        pass
    wave.set_terrain(plan, empty.strips)
    assert wave.plan is None and wave.describe() == "no ground loaded to probe here yet"
    plan = wave.wants_plan(37.35, -118.6, 1250.0, *winds)
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    wave.set_air(None, *winds, False)
    assert "not over 15 kt: no wave" in wave.describe()
    wave.set_air(None, *uniform(16.0 * wv.KT_TO_MS), False)
    assert "trapped wave" in wave.describe() or "goes up over the ground" in wave.describe()
    wave.forget_terrain()
    assert wave.describe() == "probing the ground"


def test_lens_downwind_of_a_felt_band_on_bishops_terrain():
    from xp_gliding.adapter.lenticular import site_for
    wave = wt.TerrainWave()
    lat, lon = 37.35, -118.45
    surveyed(wave, lat, lon, grid_ground("bishop"))
    handover = wv.Handover()
    handover.push(wt.TerrainWave())
    assert site_for(wave, handover, lat, lon, 3.0) is None
    handover.advance(wv.AIR_HANDOVER_S)
    lens = site_for(wave, handover, lat, lon, 3.0)
    assert lens is not None
    e, n = wave.frame.to_enu(lens.lat, lens.lon)
    marks = wv.felt_marks(wave, None, lat, lon, lens.msl_m, 3.0)
    _, me, mn, _ = next(m for m in marks if m[0] == lens.key)
    assert e - me == pytest.approx(0.25 * wave.wavelength_m * wave.down_e, abs=1e-6)
    assert n - mn == pytest.approx(0.25 * wave.wavelength_m * wave.down_n, abs=1e-6)
    assert site_for(wave, None, lat + 0.05, lon, 3.0, lens) == lens
    assert site_for(wave, None, lat, lon, 0.0) is None
    wave.set_air(None, *WEST, True)  # uniform wind in standard air
    assert wave.kind == "rising" and site_for(wave, None, lat, lon, 3.0, lens) is None


class LensSky:
    """What the lenses use of X-Plane: it keeps every (lat, lon), values and heading it was told."""

    def __init__(self, ground):
        self.ground_m, self.told, self.instances, self.unloaded = ground, [], set(), 0

    def load_file_async(self, path, callback):
        callback("obj", path)

    def unload(self, obj):
        self.unloaded += 1

    def create(self, obj, refs):
        assert refs[-1] == "xp_gliding/clouds/scale" and len(refs) == 5
        self.instances.add(f"inst{len(self.told)}")
        return f"inst{len(self.told)}"

    def destroy(self, instance):
        self.instances.remove(instance)

    def auto_shift(self, instance):
        pass

    def frame_s(self):
        return 0.02

    def world_to_local(self, lat, lon, msl_m):
        return lat, msl_m, lon

    def set_position(self, instance, x, y, z, values, heading=0.0):
        assert instance in self.instances
        self.told.append(((x, z, y, heading), tuple(values)))


def bishops_lenses(tmp_path, **kwargs):
    from types import SimpleNamespace

    from xp_gliding.adapter.lenticular import Lenticular
    ground = grid_ground("bishop")
    wave = wt.TerrainWave()
    s = SimpleNamespace(lat=37.35, lon=-118.45)
    plan = surveyed(wave, s.lat, s.lon, ground, **kwargs)
    path = os.path.join(os.path.dirname(wt.__file__), "..", "assets", "wave", "lenticular.obj")
    return wave, s, ground, plan, Lenticular(LensSky(ground), path, str(tmp_path))


def fed_places(lens, t, frames=50):
    """Runs frames at time t: {pose: the places in the drawing order it was fed in}."""
    lens.sky.told.clear()
    for _ in range(frames):
        lens.feed(t)
    found = {}
    for pose, values in lens.sky.told:
        lit = [k for k, v in enumerate(values[:-1]) if v]
        assert len(lit) <= 1 and values[-1] == 1.0
        if lit:
            found.setdefault(pose, set()).update(lit)
    return found


def test_lens_keeps_its_place_and_pose_when_bishops_terrain_is_surveyed_again(tmp_path):
    angle, speed = math.radians(70.0), 30.0 * wv.KT_TO_MS
    winds = (WEST[0], [speed * math.sin(angle)] * len(WEST[0]), [speed * math.cos(angle)] * len(WEST[0]))
    wave, s, ground, old_plan, lens = bishops_lenses(tmp_path, winds=winds)
    old_crest = wave.crest_msl_m
    lens.update(wave, None, s, 3.0, 0.0)
    old_sites, old_lenses = lens.sites, list(lens.lenses)
    assert len(old_sites) >= 2 and all(site.key[0] == old_plan.plan_id for site in old_sites)
    assert len(lens.sky.instances) == 1 and lens.count == len(old_sites)

    s.lat, s.lon = wave.frame.to_latlon(-8300.0 * wave.axis_e, -8300.0 * wave.axis_n)
    plan = wave.wants_plan(s.lat, s.lon, 1250.0, *winds)
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.set_terrain(plan, survey.strips)
    assert wave.crest_msl_m != old_crest and wave.previous is not None
    t = 100.0  # long filled: fed at the steady rate
    lens.update(wave, None, s, 3.0, t)
    for _ in range(int(wt.HANDOVER_S)):
        lens.update(wave, None, s, 3.0, t)
        assert lens.sites[:len(old_sites)] == old_sites
        wave.advance(1.0)
        t += 1.0
    wave.advance(0.001)
    lens.update(wave, None, s, 3.0, t)
    # Every lens still in range of the new plan stands where it stood, with the new plan's key,
    # neither moved nor filled again.
    kept = [(one, old) for one, old in zip(old_lenses, old_sites) if one in lens.lenses]
    assert kept and all(one.site == old._replace(key=one.site.key) for one, old in kept)
    assert all(one.site.key[0] == plan.plan_id and one.rate == 1.0 for one, _ in kept)
    found = fed_places(lens, t)
    assert all(tuple(old[1:]) in found for _, old in kept)
    # One that has gone is fed no more.
    assert set(found) <= {tuple(site[1:]) for site in lens.sites}

    lens.update(wave, None, s, 0.0, t)
    assert not lens.lenses and not lens.sky.instances and lens.count == 0


def test_lens_fills_fast_where_it_appears_then_rests_then_is_fed_steadily(tmp_path):
    from xp_gliding.adapter import lenticular as lt
    wave, s, _, _, lens = bishops_lenses(tmp_path)
    rates, filled = [], [lens.filled]
    for t in range(0, 20):
        lens.update(wave, None, s, 3.0, float(t))
        rates.append([one.rate for one in lens.lenses])
        filled.append(lens.filled)
    assert filled == [False] * (1 + int(lt.FILL_S)) + [True] * (20 - int(lt.FILL_S))
    fill, rest = int(lt.FILL_S), int(lt.REST_S)
    count = len(rates[0])
    assert count >= 2
    assert rates == [[r] * count for r in [lt.FILL_RATE] * fill + [0.0] * rest + [1.0] * (20 - fill - rest)]
    assert all(lens.feeder.fed[one].rate == 1.0 for one in lens.lenses)
    # The sky's clock back: the same lenses, fed on.
    lens.update(wave, None, s, 3.0, 5.0)
    assert len(lens.lenses) == count and all(lens.feeder.fed[one].rate == 1.0 for one in lens.lenses)
    assert len(fed_places(lens, 10.0)) == count


def test_a_nearer_lens_is_drawn_over_a_farther_one(tmp_path):
    from xp_gliding.adapter import lenticular as lt
    wave, s, _, _, lens = bishops_lenses(tmp_path)
    lens.update(wave, None, s, 3.0, 0.0)
    e, n = wave.frame.to_enu(s.lat, s.lon)
    found = fed_places(lens, 10.0)
    assert len(found) == len(lens.lenses) >= 2 and all(len(k) == 1 for k in found.values())
    by_distance = sorted((math.dist((e, n), wave.frame.to_enu(*pose[:2])), k.copy().pop()) for pose, k in found.items())
    assert [k for _, k in by_distance] == sorted(k for _, k in by_distance)  # the ring 0's drawn last
    # The places are kept while they are right, or nearly.
    assert lt.places([(5000.0, None), (1000.0, None), (9000.0, None)]) == [1, 0, 2]
    assert lt.places([(5000.0, 1), (4600.0, 2)]) == [1, 2]
    assert lt.places([(5000.0, 1), (4400.0, 2)]) == [1, 0]
    assert lt.places([(5000.0, 1), (9000.0, None), (1000.0, None)]) == [1, 2, 0]
    assert lt.places([(5000.0, 0), (1000.0, None)]) == [1, 0]  # no room before it


def test_one_lens_a_band_on_bishops_terrain():
    """Juan Luis, 2026-12-13, after his VR flight on the lens: "solo va a salir una lenticular?",
    then "Sí, una por banda". Each band near the glider gets one lens, over its strongest mark."""
    from xp_gliding.adapter.lenticular import BAND_SHARE, MAX_LENSES, sites_for
    wave = wt.TerrainWave()
    lat, lon = 37.35, -118.45
    surveyed(wave, lat, lon, grid_ground("bishop"))
    found = sites_for(wave, None, lat, lon, 3.0)
    assert 2 <= len(found) <= MAX_LENSES and all(i is None for i, _ in found)
    sites = [site for _, site in found]
    downs = sorted(sum(a * b for a, b in zip(wave.frame.to_enu(site.lat, site.lon), (wave.down_e, wave.down_n)))
                   for site in sites)
    assert all(b - a >= BAND_SHARE * wave.wavelength_m for a, b in zip(downs, downs[1:]))
    # The first is the strongest band's, as the single lens was.
    from xp_gliding.adapter.lenticular import site_for
    assert sites[0] == site_for(wave, None, lat, lon, 3.0)
    # Every band mark is within half a wavelength of a lens's band: no band left without one.
    level = sites[0].msl_m
    shift = 0.25 * wave.wavelength_m
    for _, me, mn, _ in wv.felt_marks(wave, None, lat, lon, level, 3.0):
        down = me * wave.down_e + mn * wave.down_n + shift
        assert min(abs(down - d) for d in downs) < BAND_SHARE * wave.wavelength_m
    # Kept as they are, in their order, as the glider moves along the ridge.
    lat2, lon2 = wave.frame.to_latlon(*(c + 3000.0 * a for c, a in zip(wave.frame.to_enu(lat, lon),
                                                                        (wave.axis_e, wave.axis_n))))
    again = sites_for(wave, None, lat2, lon2, 3.0, sites)
    assert [i for i, _ in again][:len(sites)] == list(range(len(sites)))
    assert [site for _, site in again][:len(sites)] == sites


# --- Neon's audit of 2.12.1, 2026-12-23 ----------------------------------------------------------

def wind_from(deg, knots_at_feet):
    to = math.radians(deg + 180.0)
    kt = [v for _, v in knots_at_feet]
    return ([ft * 0.3048 for ft, _ in knots_at_feet], [v * wv.KT_TO_MS * math.sin(to) for v in kt],
            [v * wv.KT_TO_MS * math.cos(to) for v in kt])


J_WIND = ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50))


@pytest.mark.parametrize("day", [((5000, 10), (13000, 25), (25000, 50)), ((5000, 10), (12000, 25), (30000, 65))])
@pytest.mark.parametrize("peak_ms", [2.0, 3.0])
@pytest.mark.parametrize("terrain", [False, True])
def test_the_weathers_wave_has_its_lenses_where_it_still_lifts(day, peak_ms, terrain):
    """They were put at the top of the layers, 7.5 to 9 km up by the jet, where nothing lifts 0.5 m/s:
    none on a classic wave day."""
    from xp_gliding.adapter.lenticular import CLEARANCE_M, sites_for
    lat, lon, winds = 37.35, -118.45, wind_from(250.0, day)
    if terrain:
        wave = wt.TerrainWave()
        surveyed(wave, lat, lon, grid_ground("bishop"), winds=winds, from_weather=True)
    else:
        wave = wv.Wave(wv.SIERRA_BISHOP)
        wave.set_weather(None, *winds)
    assert wave.kind == "trapped"
    found = [site for _, site in sites_for(wave, None, lat, lon, peak_ms)]
    assert len(found) >= 2
    assert all(wave.crest_msl_m + CLEARANCE_M <= site.msl_m < 6000.0 for site in found) if terrain else True


@pytest.mark.parametrize("from_deg", [230.0, 250.0, 270.0])
def test_a_higher_range_ahead_does_not_hide_the_bands_over_the_valley(from_deg):
    """The White Mountains, east of the valley and higher than the Sierra: over Chalfant Valley half
    the strips, the glider's own too, took them for the range whose lee is marked."""
    ground = grid_ground("bishop")
    wave = wt.TerrainWave()
    surveyed(wave, 37.55, -118.35, ground, winds=wind_from(from_deg, J_WIND))
    centre = int(wt.UPWIND_M / wt.STRIP_DX_M)
    ahead = [s for s in wave.strips if max(s.h_trap[centre:]) > max(s.h_trap[:centre])]
    assert len(ahead) >= 4
    assert all(s.crest_i < s.lee_i < centre for s in wave.strips)
    marked = {j for (_, j, _), _, _, _ in wave.band_marks(0.0, 4500.0, 3.0, 0.0)}
    assert len(marked) == 2 * wt.BAND_SIDE_STRIPS + 1


def test_short_of_the_crest_the_bands_over_the_range_stay_unmarked():
    """Over the Sierra's plateau the highest ground upwind is the plateau's own, and a canyon in it is
    no valley: the marks still wait for the face behind the crest ahead (the flight of 2026-12-12)."""
    def ground(lat, lon):  # a plateau, a canyon 3 km wide in it, the crest, its face, the valley
        x = LocalFrame(37.35, -118.8).to_enu(lat, lon)[0]
        if x < -40e3 or x > 15e3:
            return 1200.0
        if -10e3 < x < -7e3:
            return 1500.0
        return 3000.0 if x < 6e3 else 3900.0 if x < 10e3 else 3900.0 - 0.54 * (x - 10e3)
    wave = wt.TerrainWave()
    surveyed(wave, 37.35, -118.8, ground)
    for strip in wave.strips:
        assert strip.x_at(strip.crest_i) > 5e3 and strip.x_at(strip.lee_i) > 10e3


def sheared(turn_deg):
    """A valley's own wind to 2800 m, and from 3800 m one from the west, turn_deg to its right."""
    to = math.radians(90.0 - turn_deg)
    return ([0.0, 2800.0, 3800.0, 9000.0], [11.3 * math.sin(to)] * 2 + [12.9] * 2, [11.3 * math.cos(to)] * 2 + [0.0] * 2)


def test_a_valleys_own_wind_does_not_keep_the_wave_off():
    """The lines followed the mean wind of the first 5 km: 37 degrees off the crest's here, over the 30
    that end the wave, and no other plan was ever asked for."""
    def ridge(lat, lon):
        x = LocalFrame(-33.0, -70.0).to_enu(lat, lon)[0]
        return 1000.0 + 3000.0 * math.exp(-((x + 15e3) / 8e3) ** 2)
    winds = sheared(90.0)
    wave = wt.TerrainWave()
    surveyed(wave, -33.0, -70.0, ridge, winds=winds)
    assert wave.angle_deg > wv.MAX_ANGLE_DEG and not wave.active
    plan = surveyed(wave, -33.0, -70.0, ridge, winds=winds)  # another plan, by the crest's wind
    assert plan.bearing_deg == pytest.approx(90.0, abs=1.0)
    assert wave.active and wave.angle_deg < 1.0
    assert wave.wants_plan(-33.0, -70.0, 1000.0, *winds) is None


def test_two_plans_with_crests_in_different_winds_do_not_ask_for_each_other():
    """The wind turns with height by the crest, and each plan finds another crest: one more plan, and
    then the lines stay, whatever crest it found, until the glider is elsewhere."""
    winds = ([0.0, 2000.0, 4000.0, 9000.0], [0.0, 0.0, 15.0, 15.0], [15.0, 15.0, 0.0, 0.0])
    wave = wt.TerrainWave()
    crests = iter([3900.0, 2500.0] * 5)
    made = 0
    for _ in range(6):
        plan = wave.wants_plan(-33.0, -70.0, 500.0, *winds)
        if plan is None:
            break
        made += 1
        height = next(crests)
        heights = [height if 60 <= i <= 70 else 500.0 for i in range(plan.count)]
        wave.set_terrain(plan, [wt.Strip(offset, plan.x0, heights) for offset in plan.offsets])
        wave.set_air(None, *winds, False)
    assert made == 2
    there = wave.wants_plan(-33.0, -69.85, 500.0, *winds)  # 14 km on
    assert there is not None and there.aim_msl_m is None


def test_a_wind_that_is_not_a_number_asks_for_no_plan():
    wave = wt.TerrainWave()
    assert wave.wants_plan(37.3, -118.4, 1250.0, [1000.0, 5000.0], [math.nan, 20.0], [0.0, 0.0]) is None


def test_the_ground_that_comes_after_the_winds_were_lost_brings_no_wave_back():
    """The air of before the loss was kept: the next plan took it, and lifted for a few seconds in
    no wind (Astra's audit before 3.0)."""
    def ground(lat, lon):
        return 1250.0 + 2500.0 * math.exp(-((lon + 118.6) * 88_000.0 / 4000.0) ** 2)
    wave = wt.TerrainWave()
    plan = surveyed(wave, 37.35, -118.4, ground)
    assert wave.contributes
    survey = wt.Survey(plan)
    while not survey.step(ground, 500):
        pass
    wave.clear()
    wave.set_terrain(plan, survey.strips)
    wave.advance(wt.HANDOVER_S)
    assert not wave.contributes
