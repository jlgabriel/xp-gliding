"""Mountain wave (engine/wave.py): Scorer's trapped lee wave, held to the full linear solution.

The oracle: steady, linear, two-dimensional flow over a bell-shaped ridge h(x) = h0 a^2 / (x^2 +
a^2), solved in Fourier space. Each wavenumber k obeys w'' + (l^2 - k^2) w = 0, with w = i k U h
at the ground, continuity of w and w' at the layers' interface, and above it the root that decays
or carries energy up. The trapped mode is a pole on the real k axis: a little Rayleigh friction
(l^2 -> l^2 (1 + i delta / k)) moves it off and puts the waves downwind, as causality does. Tests
may use numpy; the plugin does not.
"""

import math
import types

import numpy as np
import pytest

from xp_gliding.engine import wave as wv
from xp_gliding.engine.geo import LocalFrame

U, L_LOWER, L_UPPER, DEPTH = 20.0, 1e-3, 4e-4, 2500.0  # the case checked first (10.9 km)


def full_solution(x, z, u, l_lower, l_upper, depth, h0=300.0, half_width=2500.0, friction=2e-5):
    """Linear w (m/s) on the grid x (m, even spacing) at height z above the ground."""
    n, dx = x.size, x[1] - x[0]
    k = 2.0 * np.pi * np.fft.fftfreq(n, dx)
    with np.errstate(all="ignore"):
        damp = 1.0 + 1j * friction / np.where(k == 0.0, 1.0, k)
        m = np.sqrt(l_lower ** 2 * damp - k ** 2 + 0j)
        mu = np.sqrt(k ** 2 - l_upper ** 2 * damp + 0j)
        mu = np.where(mu.real < 0.0, -mu, mu)  # decaying (or, with the friction, carrying energy up)
        h_hat = h0 * half_width * np.pi * np.exp(-np.abs(k) * half_width) / dx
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


def extremes(x, w, lo, hi):
    sel = (x > lo) & (x < hi)
    xs, ws = x[sel], w[sel]
    up = np.where((ws[1:-1] > ws[:-2]) & (ws[1:-1] > ws[2:]))[0] + 1
    down = np.where((ws[1:-1] < ws[:-2]) & (ws[1:-1] < ws[2:]))[0] + 1
    return xs[up], ws[up], xs[down], ws[down]


@pytest.fixture(scope="module")
def oracle():
    x = np.arange(-200e3, 600e3, 50.0)
    return x, full_solution(x, 1500.0, U, L_LOWER, L_UPPER, DEPTH)


def test_the_trapping_condition():
    assert wv.trapped(1e-3, 4e-4, 2500.0)
    assert not wv.trapped(4e-4, 1e-3, 2500.0)  # more stable above: nothing trapped
    assert not wv.trapped(1e-3, 1e-3, 2500.0)  # one layer
    critical = math.sqrt(4e-4 ** 2 + (math.pi / (2 * 2500.0)) ** 2)
    assert not wv.trapped(0.999 * critical, 4e-4, 2500.0)
    assert wv.trapped(1.001 * critical, 4e-4, 2500.0)
    assert wv.trapped_mode(4e-4, 1e-3, 2500.0) is None


def test_the_root_solves_the_dispersion_relation():
    k, m, mu = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    assert L_UPPER < k < L_LOWER
    assert math.pi / 2 < m * DEPTH < math.pi
    assert math.tan(m * DEPTH) == pytest.approx(-m / mu, rel=1e-9)
    assert 2 * math.pi / k == pytest.approx(10890.0, abs=10.0)


def test_the_waves_stand_downwind_only(oracle):
    x, w = oracle
    upwind = np.abs(w[(x > -60e3) & (x < -20e3)]).max()
    downwind = np.abs(w[(x > 20e3) & (x < 60e3)]).max()
    assert upwind < 0.05 * downwind


def test_the_wavelength_is_the_full_solutions(oracle):
    x, w = oracle
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    ups, _, downs, _ = extremes(x, w, 15e3, 70e3)  # past the ridge's own forcing
    assert np.diff(ups).mean() == pytest.approx(2 * math.pi / k, rel=0.01)
    assert np.diff(downs).mean() == pytest.approx(2 * math.pi / k, rel=0.01)


def test_the_phase_is_the_full_solutions(oracle):
    """First updraft half a wavelength downwind of the crest and the next downdraft at one, after
    the sink over the lee slope itself; the closed form puts them there. The closed form leaves
    the lee slope's sink out (its ramp): there X-Plane's own lee sink stands."""
    x, w = oracle
    k, _, _ = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    lam = 2 * math.pi / k
    ups, _, downs, _ = extremes(x, w, 0.0, 70e3)
    assert downs[0] < 0.1 * lam  # the lee slope's sink
    assert ups[0] == pytest.approx(0.5 * lam, abs=0.03 * lam)
    assert downs[1] == pytest.approx(lam, abs=0.03 * lam)
    wave = wv.Wave(wv.Ridge("test", 0.0, 0.0, 1.0, 0.0, 1000.0, 0.0, DEPTH, L_LOWER, L_UPPER))
    wave.set_wind(-U, 0.0)  # across a north-south ridge, toward the west
    closed = [wave.w_at(xi, 50e3, 1500.0, 1500.0, 3.0) for xi in (0.5 * lam, lam, 1.5 * lam)]
    assert closed[0] > 0 and closed[1] < 0 and closed[2] > 0


def test_the_vertical_shape_is_the_full_solutions():
    """The ratio of the wave aloft to the wave low, at the same crest, as the mode gives it."""
    x = np.arange(-200e3, 600e3, 50.0)
    k, m, mu = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    lam = 2 * math.pi / k
    sel = (x > 2 * lam) & (x < 4 * lam)
    amp = {z: np.abs(full_solution(x, z, U, L_LOWER, L_UPPER, DEPTH)[sel]).max() for z in (800.0, 1500.0, 4000.0)}
    for z in (800.0, 4000.0):
        assert amp[z] / amp[1500.0] == pytest.approx(wv.profile(z, m, mu, DEPTH) / wv.profile(1500.0, m, mu, DEPTH),
                                                     rel=0.05)


def test_the_profile_peaks_at_one_and_decays_aloft():
    k, m, mu = wv.trapped_mode(L_LOWER, L_UPPER, DEPTH)
    zs = np.linspace(0.0, 10000.0, 2001)
    phi = [wv.profile(z, m, mu, DEPTH) for z in zs]
    assert max(phi) == pytest.approx(1.0, abs=1e-4)
    assert wv.profile(-100.0, m, mu, DEPTH) == 0.0
    assert wv.profile(DEPTH + 1.0 / mu, m, mu, DEPTH) == pytest.approx(math.sin(m * DEPTH) / math.e, rel=1e-6)
    # continuous at the interface
    assert wv.profile(DEPTH - 1e-6, m, mu, DEPTH) == pytest.approx(wv.profile(DEPTH + 1e-6, m, mu, DEPTH), rel=1e-6)


def test_the_fades():
    lam = 15000.0
    assert wv.train(-10.0, lam) == 0.0
    assert wv.train(0.0, lam) == 0.0
    assert 0.0 < wv.train(0.1 * lam, lam) < wv.train(0.25 * lam, lam)
    assert wv.train(0.5 * lam + 4 * lam, lam) == pytest.approx(wv.train(0.5 * lam, lam) / math.e, rel=1e-9)
    assert wv.ends(1000.0, 50e3) == 1.0
    assert wv.ends(-0.5 * wv.END_FADE_M, 50e3) == pytest.approx(0.5)
    assert wv.ends(50e3 + wv.END_FADE_M, 50e3) == 0.0
    assert wv.xp_ridge_fade(0.0) == 1.0
    assert wv.xp_ridge_fade(500.0) == pytest.approx(0.54, abs=0.02)  # test H: about 0.5 at 500 m
    assert wv.xp_ridge_fade(wv.XP_RIDGE_TOP_M) == 0.0


def bishop(wind_from_deg, kt):
    wave = wv.Wave(wv.SIERRA_BISHOP)
    a = math.radians(wind_from_deg)
    wave.set_wind(-kt * wv.KT_TO_MS * math.sin(a), -kt * wv.KT_TO_MS * math.cos(a))
    return wave


def test_bishops_ridge_and_layers():
    wave = bishop(250.0, 30.0)
    assert wave.trapped and wave.active
    assert 40e3 < wave.length_m < 60e3
    assert wave.wavelength_m == pytest.approx(15000.0, rel=0.03)
    assert wave.angle_deg < 3.0
    # Bishop's airfield lies in the lee, about 33 km downwind of the crest, within the ridge's length.
    x, s = wave.position(37.373, -118.364)
    assert 28e3 < x < 38e3 and 0.0 < s < wave.length_m


def test_a_wind_from_the_other_side_puts_the_wave_on_the_other_side():
    west, east = bishop(250.0, 30.0), bishop(70.0, 30.0)
    x_w, s = west.position(37.373, -118.364)
    x_e, s_e = east.position(37.373, -118.364)
    assert x_e == pytest.approx(-x_w) and s_e == pytest.approx(s)
    lam = west.wavelength_m
    # Half a wavelength east of the crest with a west wind, and west of it with an east wind.
    frame = LocalFrame(wv.SIERRA_BISHOP.lat1, wv.SIERRA_BISHOP.lon1)
    mid = 0.5 * west.length_m
    for wave, side in ((west, 1.0), (east, -1.0)):
        e = mid * wave.axis_e + side * 0.5 * lam * west.down_e
        n = mid * wave.axis_n + side * 0.5 * lam * west.down_n
        lat, lon = frame.to_latlon(e, n)
        x, s = wave.position(lat, lon)
        assert x == pytest.approx(0.5 * lam, rel=1e-6)
        assert wave.w_at(x, s, 4000.0, 2700.0, 3.0) == pytest.approx(3.0 * wv.profile(
            4000.0 - 1250.0, wave.m, wave.mu, 3000.0) * wv.train(x, lam), rel=1e-9)


def test_no_wave_in_a_weak_wind_or_along_the_ridge():
    assert not bishop(250.0, 12.0).active
    assert bishop(250.0, 16.0).active
    assert not bishop(250.0 + 45.0, 40.0).active  # 45 degrees off square
    assert bishop(250.0 + 25.0, 40.0).active
    wave = bishop(250.0, 12.0)
    assert wave.w_at(7500.0, 20e3, 4000.0, 2700.0, 3.0) == 0.0


def test_the_wave_fades_into_x_planes_ridge_near_the_ground():
    wave = bishop(250.0, 30.0)
    x = 0.5 * wave.wavelength_m
    aloft = wave.w_at(x, 20e3, 3000.0, 1500.0, 3.0)
    low = wave.w_at(x, 20e3, 3000.0, 300.0, 3.0)
    assert aloft > 0.0
    assert low == pytest.approx(aloft * (1 - wv.xp_ridge_fade(300.0)) / (1 - wv.xp_ridge_fade(1500.0)))
    assert wave.w_at(x, 20e3, 3000.0, 0.0, 3.0) == 0.0


def test_the_wave_is_strong_enough_aloft_to_climb():
    """With 3 m/s the first band still lifts well above the crest: 1000 m of climb is there."""
    wave = bishop(250.0, 30.0)
    x = 0.5 * wave.wavelength_m
    for msl, least in ((4000.0, 2.5), (5000.0, 2.2), (6000.0, 1.6)):
        assert wave.w_at(x, 20e3, msl, 3000.0, 3.0) > least
    assert wave.w_at(x, 20e3, 8000.0, 6000.0, 3.0) > 1.0


# --- the adapter ---------------------------------------------------------------------

from xp_gliding.adapter import aircraft, config  # noqa: E402
from xp_gliding.adapter.core import AircraftState, Injection, Injector  # noqa: E402

BISHOP_NOON = 20 * 3600.0
# X-Plane's layers as the plugin reads them: altitudes m MSL, speeds kt, directions from.
WEST_WIND = ((1500.0, 3400.0, 5000.0, 7600.0), (10.0, 26.0, 38.0, 50.0), (250.0, 250.0, 250.0, 250.0))


def glider_at(wave, x, msl_m, agl_m, wind_e=0.0):
    """A glider x downwind of the crest, halfway along the ridge, flying along it."""
    mid = 0.5 * wave.length_m
    lat, lon = wave.frame.to_latlon(mid * wave.axis_e + x * wave.down_e, mid * wave.axis_n + x * wave.down_n)
    s = AircraftState()
    s.lat, s.lon, s.msl_m, s.agl_m, s.tas_ms = lat, lon, msl_m, agl_m, 28.0
    s.psi_deg, s.mass_kg, s.rho, s.sky_t_s, s.day = 340.0, 541.0, 0.8, BISHOP_NOON, 340
    s.wind_x_ms = wind_e
    return s


def flown(wave_ms, x_in_wavelengths, wind_e=0.0, thermals=False):
    inj_ = Injector(config.Settings({"wave_ms": wave_ms, "thermals_enabled": thermals}), aircraft.DEFAULT_GEOMETRY)
    inj_.wave_update(*WEST_WIND)
    inj_.advance_wave(wv.AIR_HANDOVER_S)  # eased in from no wave
    s = glider_at(inj_.wave, x_in_wavelengths * inj_.wave.wavelength_m, 5000.0, 3000.0, wind_e)
    inj_.carry(s)
    inj_.slow_update(s)
    return inj_, inj_.step(s, Injection())


def test_the_wing_feel_and_sharper_edges_leave_the_waves_roll_as_physics_gives_it():
    """An outside review of 2.9: over Bishop, 0.30 wavelengths past the crest at 5000 m, thermals and
    edges off, the roll moment was -19.1, -38.1 and -95.3 N.m at Wing feel x1, x2 and x5 for the
    same 0.718 m/s. Wing feel and the sharper edges are the thermals' (the Thermals menu): the
    wave's gradient now rolls the wing as physics gives it, whatever the gain."""
    def roll(gain, edges):
        inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "roll_gain": gain,
                                         "edge_enabled": edges}), aircraft.DEFAULT_GEOMETRY)
        inj_.wave_update(*WEST_WIND)
        inj_.advance_wave(wv.AIR_HANDOVER_S)
        s = glider_at(inj_.wave, 0.30 * inj_.wave.wavelength_m, 5000.0, 3000.0)
        inj_.carry(s)
        inj_.slow_update(s)
        out = inj_.step(s, Injection())
        return out.roll_nm, out.w_centre, out.kick_n

    physics, w, _ = roll(1.0, False)
    assert physics != 0.0 and w > 0.5
    for gain in (0.0, 2.0, 5.0):
        assert roll(gain, False)[0] == pytest.approx(physics, rel=1e-9)
    for _ in range(3):
        edged, w_edged, kick = roll(5.0, True)
    assert edged == pytest.approx(physics, rel=1e-9) and w_edged == pytest.approx(w) and kick == 0.0


def test_the_sharper_edges_give_the_wave_no_kick_or_bumps_crossing_the_band(monkeypatch):
    """The same review, its follow-up: a new injector each call sees only the edges' first sample.
    One injector, edges on, Wing feel x5, crossing the band at 28 m/s for 120 simulated seconds at
    60 fps: the wave's lift changes (0.7 to 2.2 m/s in the review), and the kick and the edge's
    bumps, the thermals' only, stay at nothing (in 2.9.1 the kick reached 16.8 N)."""
    from xp_gliding.adapter import core
    clock = types.SimpleNamespace(t=1000.0)
    monkeypatch.setattr(core, "time", types.SimpleNamespace(perf_counter=lambda: clock.t,
                                                            monotonic=lambda: clock.t))
    inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "roll_gain": 5.0,
                                     "edge_enabled": True}), aircraft.DEFAULT_GEOMETRY)
    inj_.wave_update(*WEST_WIND)
    inj_.advance_wave(wv.AIR_HANDOVER_S)
    dt = 1.0 / 60.0
    x0 = 0.30 * inj_.wave.wavelength_m
    s = glider_at(inj_.wave, x0, 5000.0, 3000.0)
    inj_.carry(s)
    inj_.slow_update(s)
    lifts = []
    for i in range(int(120.0 / dt)):
        s = glider_at(inj_.wave, x0 + 28.0 * dt * i, 5000.0, 3000.0)
        s.sky_t_s = BISHOP_NOON + dt * i
        clock.t += dt
        inj_.carry(s)
        out = inj_.step(s, Injection())
        assert out.kick_n == 0.0 and inj_.turb_ms == 0.0
        lifts.append(out.w_centre)
    assert min(lifts) < 1.0 and max(lifts) > 2.0  # the band crossed


def test_the_injector_lifts_the_glider_in_the_band():
    inj_, out = flown(3.0, 0.5)
    wave = inj_.wave
    assert wave.active
    # 3800 m MSL, between 26 kt at 3400 m and 38 kt at 5000 m, from 250: nearly square.
    assert wave.across_ms / wv.KT_TO_MS == pytest.approx(26.0 + 12.0 * 400.0 / 1600.0, rel=0.01)
    expected = wave.w_at(0.5 * wave.wavelength_m, 0.5 * wave.length_m, 5000.0, 3000.0, 3.0)
    assert expected > 2.0
    assert out.w_centre == pytest.approx(expected, rel=1e-3)
    assert inj_.wave_w_ms == pytest.approx(expected, rel=1e-3)
    assert inj_.wave_x_m == pytest.approx(0.5 * wave.wavelength_m, abs=1.0)
    assert out.force_n > 0.0
    _, sink = flown(3.0, 1.0)
    assert sink.w_centre < -1.8  # the next band down, a little weaker downwind


def test_no_wave_when_it_is_off():
    inj_, out = flown(0.0, 0.5)
    assert not inj_.wave.active and out.w_centre == 0.0 and out.force_n == 0.0


def test_the_wave_stays_on_the_ground_while_the_air_drifts():
    """Thermals drift with the wind; the wave does not."""
    _, calm = flown(3.0, 0.5)
    inj_, windy = flown(3.0, 0.5, wind_e=15.0)
    s = glider_at(inj_.wave, 0.5 * inj_.wave.wavelength_m, 5000.0, 3000.0, 15.0)
    for k in range(1, 300):  # five minutes of wind carrying the sky
        s.sky_t_s = BISHOP_NOON + k
        inj_.carry(s)
    assert inj_.step(s, Injection()).w_centre == pytest.approx(calm.w_centre, rel=1e-9)


def test_the_band_marks_stand_on_the_bands_best_lines():
    wave = bishop(250.0, 30.0)
    lam = wave.wavelength_m
    s = 13 * wv.BAND_MARK_STEP_M
    marks = wave.band_marks(s, 4500.0, 3.0)
    keys = {key for key, *_ in marks}
    assert {band for band, _ in keys} == {0, 1, 2}
    assert len(marks) == 3 * (2 * wv.BAND_MARK_SIDE + 1)  # mid-ridge: every step is on it
    for (band, step), e, n, w in marks:
        x, along = e * wave.down_e + n * wave.down_n, e * wave.axis_e + n * wave.axis_n
        assert x == pytest.approx((band + 0.5) * lam)
        assert along == pytest.approx(step * wv.BAND_MARK_STEP_M)
        assert abs(along - s) <= wv.BAND_MARK_SIDE * wv.BAND_MARK_STEP_M + 0.5 * wv.BAND_MARK_STEP_M
        assert w == pytest.approx(wave.w_at(x, along, 4500.0, 5000.0, 3.0))
        # The best line: the lift a little up or down the wind is less.
        assert w > wave.w_at(x + 0.05 * lam, along, 4500.0, 5000.0, 3.0)
        assert w > wave.w_at(x - 0.05 * lam, along, 4500.0, 5000.0, 3.0)
    # The keys stay as the glider moves along by less than half a step.
    assert {k for k, *_ in wave.band_marks(s + 0.4 * wv.BAND_MARK_STEP_M, 4500.0, 3.0)} == keys


def test_no_band_marks_past_the_ridge_without_a_wave_or_where_it_is_weak():
    wave = bishop(250.0, 30.0)
    assert len(wave.band_marks(-6000.0, 4500.0, 3.0)) < len(wave.band_marks(20e3, 4500.0, 3.0))
    assert wave.band_marks(-20e3, 4500.0, 3.0) == []  # well past the ridge's end
    assert wave.band_marks(20e3, 4500.0, 0.0) == []
    assert wave.band_marks(20e3, 1200.0, 3.0) == []  # under the valley's reference level
    weak = wave.band_marks(20e3, 4500.0, 0.8)  # the third band, decayed, is under the least lift
    assert weak and all(band < 2 for (band, _), *_ in weak)
    assert bishop(250.0, 10.0).band_marks(20e3, 4500.0, 3.0) == []


def weather_wave(day_ft_kt, from_deg=250.0):
    """Bishop's wave with the air from X-Plane's standard temperatures and these winds."""
    from xp_gliding.engine import wave_air as wa
    heights = [ft * 0.3048 for ft, _ in day_ft_kt]
    b = math.radians(from_deg)
    east = [-kt * wv.KT_TO_MS * math.sin(b) for _, kt in day_ft_kt]
    north = [-kt * wv.KT_TO_MS * math.cos(b) for _, kt in day_ft_kt]
    wave = wv.Wave(wv.SIERRA_BISHOP)
    # X-Plane 12.4.4's own temperatures aloft over Bishop, ISA (read 2026-12-11): they bend toward
    # the tropopause from about 10 km, which a plain -6.5 K/km to 11 km does not.
    temps = wa.temperature_table(
        (0.0, 540.1, 988.5, 1948.3, 3010.8, 4206.5, 5572.0, 7182.3, 9160.2, 10362.9, 11887.2, 13594.1),
        (15.0, 11.49, 8.58, 2.34, -4.56, -12.32, -21.19, -31.63, -44.46, -52.25, -56.5, -56.5))
    wave.set_weather(temps, heights, east, north)
    return wave


STEEP = ((5000, 10), (13000, 30), (18000, 60))
TEST_J = ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50))
EVEN = ((5000, 10), (13000, 30), (25000, 30))  # the same wind above the crest: nothing traps a wave


def test_the_weather_makes_a_trapped_wave_or_one_that_goes_up_or_none():
    trapped = weather_wave(STEEP)
    assert trapped.active and trapped.kind == "trapped" and trapped.from_weather
    assert 12e3 < trapped.wavelength_m < 18e3
    assert trapped.share == pytest.approx(1.0, abs=0.1)  # about 30 kt at the crest
    x = trapped.band_x(0)
    assert trapped.w_at(x, 20e3, 4500.0, 3000.0, 3.0) > 1.5
    assert trapped.w_at(-2000.0, 20e3, 4500.0, 3000.0, 3.0) == 0.0  # nothing upwind
    assert "trapped wave, bands 1" in trapped.describe()

    test_j = weather_wave(TEST_J)  # trapped too, once X-Plane's cold top was read (Gemini's audit)
    assert test_j.kind == "trapped" and 12e3 < test_j.wavelength_m < 14.5e3

    rising = weather_wave(EVEN)
    assert rising.active and rising.kind == "rising" and not rising.trapped
    assert "goes up over the ridge" in rising.describe()
    # Its lift is aloft and tilts upwind with height; a pilot finds it near the crest.
    best = max(((x, z) for x in range(-15000, 15001, 500) for z in range(2000, 11000, 250)),
               key=lambda p: rising.w_at(p[0], 20e3, p[1], 5000.0, 3.0))
    assert abs(best[0]) < 15000.0 and best[1] > 4000.0
    assert rising.w_at(*best[:1], 20e3, best[1], 5000.0, 3.0) == pytest.approx(3.0 * rising.share, rel=0.05)
    marks = rising.band_marks(20e3, 6500.0, 3.0)
    assert marks and {band for (band, _), *_ in marks} == {0}

    calm = weather_wave(((5000, 5), (13000, 12), (25000, 20)))
    assert not calm.active and "no wave" in calm.describe()
    assert calm.w_at(7000.0, 20e3, 4500.0, 3000.0, 3.0) == 0.0


def test_a_trapped_wave_ends_at_a_critical_level():
    """The wind dies out at 24000 ft: a critical level at 7000 m MSL, and the trapped wave ends
    there; it lifted +2.30 m/s at 8000 m before (ChatGPT's review, 2026-12-11)."""
    wave = weather_wave(((5000, 10), (13000, 30), (18000, 60), (21000, 30), (24000, 0)))
    assert wave.kind == "trapped" and wave.shape.ceiling_m is not None
    ceiling_msl = wave.ridge.ref_msl_m + wave.shape.ceiling_m
    x = wave.band_x(0)
    assert wave.w_at(x, 20e3, ceiling_msl - 1000.0, 3000.0, 6.0) > 1.0
    assert 0.0 < wave.w_at(x, 20e3, ceiling_msl - 100.0, 3000.0, 6.0) < 1.0
    for msl in (ceiling_msl, ceiling_msl + 500.0, 8000.0, 10000.0):
        assert wave.w_at(x, 20e3, msl, 3000.0, 6.0) == 0.0


def test_back_to_the_air_by_hand():
    wave = weather_wave(EVEN)
    assert wave.kind == "rising"
    b = math.radians(250.0)
    wave.set_air_by_hand(-30.0 * wv.KT_TO_MS * math.sin(b), -30.0 * wv.KT_TO_MS * math.cos(b))
    hand = bishop(250.0, 30.0)
    assert wave.kind == "trapped" and not wave.from_weather and wave.share == 1.0
    assert wave.wavelength_m == hand.wavelength_m
    assert wave.w_at(7400.0, 20e3, 4500.0, 3000.0, 3.0) == hand.w_at(7400.0, 20e3, 4500.0, 3000.0, 3.0)


# --- a change of air (Astra's audit, 2026-12-12) -------------------------------------------------

def test_the_handovers_weights_add_up_and_a_renewal_starts_where_it_is():
    h = wv.Handover(4.0)
    assert h.weights() == [1.0]
    h.push("a")
    assert h.weights() == [1.0, 0.0]
    h.advance(2.0)
    assert h.weights() == pytest.approx([0.5, 0.5])  # a smoothstep's middle
    h.push("b")  # in the middle: a, then b, eased out under the new one
    assert h.weights() == pytest.approx([0.5, 0.5, 0.0])
    h.advance(1.0)
    w = h.weights()
    assert sum(w) == pytest.approx(1.0) and all(c > 0.0 for c in w)
    h.advance(1.0)  # b's own handover from a is over: a gone
    assert [lv[0] for lv in h.levels] == ["b"] and h.weights() == pytest.approx([0.5, 0.5])
    h.advance(2.0)
    assert h.levels == [] and h.weights() == [1.0]


# X-Plane's layers with the crest's wind under 15 kt (about 10 kt at 3800 m), from 250 as WEST_WIND.
WEAK_WIND = ((1500.0, 3400.0, 5000.0, 7600.0), (5.0, 9.0, 13.0, 20.0), (250.0, 250.0, 250.0, 250.0))


def frames(inj_, s, seconds, fps=60):
    """The centre's lift each frame for seconds, the handovers advanced as the plugin does."""
    out = []
    for _ in range(int(seconds * fps)):
        inj_.advance_wave(1.0 / fps)
        out.append(inj_.step(s, Injection()).w_centre)
    return out


@pytest.mark.parametrize("fps", [30, 60, 90])
def test_the_wind_crossing_15_kt_eases_the_wave_out_and_back_in(fps):
    """By hand: under 15 kt at the crest the wave stops. It went from +2.1 m/s to 0 in one frame;
    now from the lift as it was to none over AIR_HANDOVER_S, and back in the same way."""
    inj_, out = flown(3.0, 0.5)
    s = glider_at(inj_.wave, 0.5 * inj_.wave.wavelength_m, 5000.0, 3000.0)
    before = inj_.step(s, Injection()).w_centre
    assert before > 2.0
    inj_.wave_update(*WEAK_WIND)
    assert not inj_.wave.active and inj_.wave_lifts
    assert inj_.step(s, Injection()).w_centre == pytest.approx(before, abs=0.01)
    lifts = [before] + frames(inj_, s, wv.AIR_HANDOVER_S, fps)
    assert lifts[-1] == pytest.approx(0.0, abs=1e-9) and not inj_.wave_lifts
    assert max(abs(b - a) for a, b in zip(lifts, lifts[1:])) < 1.0 / fps  # under 1 m/s each second
    inj_.wave_update(*WEST_WIND)
    assert inj_.step(s, Injection()).w_centre == pytest.approx(0.0, abs=0.01)
    lifts = frames(inj_, s, wv.AIR_HANDOVER_S, fps)
    assert lifts[-1] == pytest.approx(before, rel=1e-6)
    assert max(abs(b - a) for a, b in zip(lifts, lifts[1:])) < 1.0 / fps


def test_the_wave_stands_from_the_wind_as_read_crossed_either_way():
    """From the weather, whose air is worked out again only when the winds change by 0.1 m/s: whether
    a wave stands is still the wind as read, so 15 kt (7.7167 m/s) is the same threshold up or down."""
    inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "wave_weather": True}),
                    aircraft.DEFAULT_GEOMETRY)
    w = inj_.ridge_wave
    from_deg = math.degrees(math.atan2(-w.normal_e, -w.normal_n)) % 360.0  # square onto the ridge
    up = [7.60 + 0.01 * i for i in range(25)]
    for ms in up + up[::-1]:
        kt = ms / wv.KT_TO_MS
        inj_.wave_update((1500.0, 3400.0, 5000.0, 7600.0), (kt, kt, kt, kt), (from_deg,) * 4, ISA_AIR)
        assert w.across_ms == pytest.approx(ms, abs=1e-6)
        assert w.active == (ms > wv.MIN_ACROSS_MS)


ISA_AIR = ((0.0, 540.1, 988.5, 1948.3, 3010.8, 4206.5, 5572.0, 7182.3, 9160.2, 10362.9, 11887.2, 13594.1),
           (15.0, 11.49, 8.58, 2.34, -4.56, -12.32, -21.19, -31.63, -44.46, -52.25, -56.5, -56.5))


def xp_layers(day_ft_kt, from_deg=250.0):
    return (tuple(ft * 0.3048 for ft, _ in day_ft_kt), tuple(float(kt) for _, kt in day_ft_kt),
            (from_deg,) * len(day_ft_kt))


def test_the_weather_turning_trapped_rising_and_calm_has_no_step():
    """From the weather: a trapped wave, then one going up, then none, and a change in the middle of
    a handover: each starts from the lift as it is, and AIR_HANDOVER_S later is the new wave's."""
    inj_ = Injector(config.Settings({"wave_ms": 3.0, "thermals_enabled": False, "wave_weather": True}),
                    aircraft.DEFAULT_GEOMETRY)
    inj_.wave_update(*xp_layers(STEEP), ISA_AIR)
    inj_.advance_wave(wv.AIR_HANDOVER_S)
    assert inj_.wave.kind == "trapped"
    s = glider_at(inj_.wave, inj_.wave.band_x(0), 5000.0, 3000.0)
    inj_.carry(s)
    inj_.slow_update(s)
    last = inj_.step(s, Injection()).w_centre
    assert last > 1.0
    for day, kind, wait in ((EVEN, "rising", 0.5), (STEEP, "trapped", 1.0), (EVEN, "rising", 1.0),
                            (((5000, 5), (13000, 12), (25000, 20)), "none", 1.0)):
        inj_.wave_update(*xp_layers(day), ISA_AIR)
        assert (inj_.wave.kind if inj_.wave.active else "none") == kind
        assert inj_.step(s, Injection()).w_centre == pytest.approx(last, abs=0.01)
        lifts = [last] + frames(inj_, s, wait * wv.AIR_HANDOVER_S)
        assert max(abs(b - a) for a, b in zip(lifts, lifts[1:])) < 0.05
        last = lifts[-1]
    assert last == pytest.approx(0.0, abs=1e-9) and not inj_.wave_lifts


def test_turning_the_wave_off_still_ends_it_at_once():
    inj_, out = flown(3.0, 0.5)
    s = glider_at(inj_.wave, 0.5 * inj_.wave.wavelength_m, 5000.0, 3000.0)
    inj_.wave_update(*WEAK_WIND)  # easing out...
    inj_.settings.wave_ms = 0.0
    inj_.wave_update(*WEAK_WIND)
    assert not inj_.wave_lifts and inj_.step(s, Injection()).w_centre == 0.0
