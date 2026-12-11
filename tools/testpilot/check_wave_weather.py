"""Check in X-Plane of the wave's air from the weather (engine/wave_air.py) and its band markers.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_wave_weather.py [--look | --ceiling]

Five air starts over the Owens Valley, each with a wind from 250 degrees in X-Plane's custom
weather, the wave at 3 m/s and "Wave from X-Plane's weather" on: a steep wave day (30 kt at 13000
ft, 60 kt at 18000 ft) and test J's (26 kt at 11000 ft to 50 kt at 25000 ft), both trapped, an even
one (30 kt from 13000 ft up, nothing to trap it: rising), a light one (20 kt at 25000 ft), and one
near the trapped/rising threshold (35.73 kt at 25000 ft), where the trapped shape's normalization
took 118 ms before 2026-12-11. In each the plugin's verdict (`wave/kind`, its wavelength and share)
is set against the engine's own, worked out here from the temperatures and winds X-Plane gives at
the aircraft: trapped, going up over the ridge, none. The plugin's slowest frame while the wave is
set up is told, and the pilot's oxygen is checked: turned on before each air start, it must be off,
X-Plane's own system back, after it (off at the start of every flight).

--look starts on the steep day's first band, flying along it with the training markers on, counts
the band marks, and leaves the sim paused for a screenshot.

--ceiling: two days whose wind across dies out at 24000 ft, a critical level: one trapped, one
rising. Air starts on the best line under, just under and over the critical level: the plugin's
lift at the glider is set against the engine's there, and must be 0 at and above the level.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import air_start, weather  # noqa: E402
from xp_gliding.adapter.core import wind_layers  # noqa: E402
from xp_gliding.engine import wave as wv  # noqa: E402
from xp_gliding.engine.wave_air import temperature_table  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
DAYS = (
    ("steep", ((5000, 10), (13000, 30), (18000, 60)), 1),
    ("test J", ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50)), 1),
    ("even", ((5000, 10), (13000, 30), (25000, 30)), 2),
    ("light", ((5000, 5), (13000, 10), (25000, 20)), 0),
    ("threshold", ((5000, 10), (13000, 30), (25000, 35.73)), None),  # whichever the engine says
)
# A critical level at 24000 ft: the wind across dies out there.
CEILING_DAYS = (
    ("critical, trapped", ((5000, 10), (13000, 30), (18000, 60), (21000, 30), (24000, 0)), 1),
    ("critical, rising", ((5000, 10), (13000, 30), (21000, 30), (24000, 0)), 2),
)
CEILING_DZ = (-1000.0, -150.0, 300.0)  # metres from the critical level
OVERRIDE_O2 = "sim/operation/override/override_oxygen_system"
KINDS = {0: "none", 1: "trapped", 2: "rising"}


def unpause(api):
    time.sleep(3.0)
    if api.get("sim/time/paused"):
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def band_point(x, msl_m=4500.0):
    model = wv.Wave(wv.SIERRA_BISHOP)
    model.set_wind(0.94, 0.34)  # toward 070: the lee is east
    mid = 0.5 * model.length_m
    return model.frame.to_latlon(mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)


def start(api, day, x=7000.0, heading=70.0, markers=0, msl_m=4500.0):
    """An air start on this day; the plugin's slowest frame from then on starts again at 0. The
    pilot's oxygen is turned on before it, and the new flight must turn it off: (on before, off
    after) as (override, setting) pairs."""
    try:  # the web API knows the plugin's datarefs only once a flight has loaded
        api.set(G + "oxygen_enabled", 1)
        time.sleep(1.0)
        before = (int(api.get(OVERRIDE_O2)), int(api.get(G + "oxygen_enabled")))
    except RuntimeError:
        before = None
    lat, lon = band_point(x)
    wind = [(ft, kt, 250.0, 0.0) for ft, kt in day]
    air_start(api, msl_m, 110.0, heading, lat, lon, weather(lat, lon, 1250.0, wind=wind))
    unpause(api)
    after = (int(api.get(OVERRIDE_O2)), int(api.get(G + "oxygen_enabled")))
    api.set(G + "frame_us_max", 0.0)
    api.set(G + "thermals_enabled", 0)
    api.set(G + "wave_weather", 1)
    api.set(G + "markers_enabled", markers)
    api.set(G + "wave_ms", 3.0)
    time.sleep(7.0)  # the wind and the air are read every 5 s
    return before, after


def engine_verdict(api):
    alt = api.get("sim/weather/aircraft/wind_altitude_msl_m")
    kt = api.get("sim/weather/aircraft/wind_speed_kts")
    deg = api.get("sim/weather/aircraft/wind_direction_degt")
    heights, east, north = wind_layers(alt, kt, deg, 0.0)
    temps = temperature_table(api.get("sim/weather/region/temperature_altitude_msl_m"),
                              api.get("sim/weather/aircraft/temperatures_aloft_deg_c"))
    model = wv.Wave(wv.SIERRA_BISHOP)
    model.set_weather(temps, heights, east, north)
    return model


def oxygen_words(before, after):
    """Whether the new flight turned the oxygen off, and the words for it."""
    good = after == (0, 0)
    return good, f"oxygen on before {before}, after the air start {after} (override, setting)"


def check_ceiling(api):
    """The lift at the glider under, just under and over a critical level, the plugin's against the
    engine's at the same place: under it some, at and over it none."""
    ok = True
    for name, day, expected in CEILING_DAYS:
        start(api, day)
        model = engine_verdict(api)
        mkind = 0 if not model.active else (1 if model.kind == "trapped" else 2)
        ceiling = model.shape.ceiling_m if model.shape is not None else (model.rising.ceiling_m if model.rising else None)
        if mkind != expected or ceiling is None:
            print(f"{name}: engine {KINDS[mkind]}, critical level {ceiling}: FAIL", flush=True)
            ok = False
            continue
        ceiling_msl = model.ridge.ref_msl_m + ceiling
        print(f"{name}: engine {KINDS[mkind]}, critical level {ceiling_msl:.0f} m MSL", flush=True)
        for dz in CEILING_DZ:
            msl = ceiling_msl + dz
            x = model.band_x(0, msl)
            before, after = start(api, day, x=x, heading=340.0, msl_m=msl)
            w = api.get(G + "wave/w_ms")
            lat, lon = api.get("sim/flightmodel/position/latitude"), api.get("sim/flightmodel/position/longitude")
            here = api.get("sim/flightmodel/position/elevation")
            agl = api.get("sim/flightmodel/position/y_agl")
            model = engine_verdict(api)
            gx, gs = model.position(lat, lon)
            expect = model.w_at(gx, gs, here, agl, 3.0)
            above = here >= ceiling_msl
            good = abs(w - expect) < 0.15 and (not above or abs(w) < 0.02) and (above or dz > -500.0 or w > 0.5)
            o2, words = oxygen_words(before, after)
            good &= o2
            ok &= good
            print(f"  {here - ceiling_msl:+5.0f} m from it ({here:.0f} m MSL, {gx / 1000:.1f} km downwind): "
                  f"plugin {w:+.2f} m/s, engine {expect:+.2f}; {words}; {'PASS' if good else 'FAIL'}", flush=True)
    return ok


def main():
    look = "--look" in sys.argv[1:]
    ceiling = "--ceiling" in sys.argv[1:]
    api = XPlaneWebAPI(timeout=120.0)
    ok = True
    for name, day, expected in ([] if look or ceiling else DAYS):
        before, after = start(api, day)
        kind = int(api.get(G + "wave/kind"))
        lam = api.get(G + "wave/wavelength_m")
        share = api.get(G + "wave/share")
        slowest_ms = api.get(G + "frame_us_max") / 1000.0
        model = engine_verdict(api)
        mkind = 0 if not model.active else (1 if model.kind == "trapped" else 2)
        good = (kind == mkind and (expected is None or mkind == expected)
                and abs(lam - model.wavelength_m) < 50.0 and abs(share - model.share) < 0.02)
        o2, words = oxygen_words(before, after)
        good &= o2 and slowest_ms < 20.0
        ok &= good
        print(f"{name}: plugin {KINDS[kind]}, {lam / 1000:.1f} km, share {share:.2f}; engine {KINDS[mkind]}, "
              f"{model.wavelength_m / 1000:.1f} km, share {model.share:.2f}: {model.describe()}; "
              f"plugin's slowest frame {slowest_ms:.1f} ms; {words} {'PASS' if good else 'FAIL'}", flush=True)
    if ceiling:
        ok = check_ceiling(api)
    if look:
        steep = DAYS[0][1]
        model = wv.Wave(wv.SIERRA_BISHOP)
        start(api, steep, x=0.0, markers=1)  # first, to read the wavelength the plugin found
        lam = api.get(G + "wave/wavelength_m")
        start(api, steep, x=0.5 * lam, heading=340.0, markers=1)
        time.sleep(4.0)
        marks = int(api.get(G + "wave/marks"))
        print(f"on the first band ({0.5 * lam / 1000:.1f} km), flying along it: {marks} band marks, "
              f"wave here {api.get(G + 'wave/w_ms'):+.2f} m/s", flush=True)
        api.command("sim/operation/pause_on")
        ok = marks > 0
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
