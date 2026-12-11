"""Check in X-Plane of the wave's air from the weather (engine/wave_air.py) and its band markers.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_wave_weather.py [--look]

Four air starts over the Owens Valley, each with a wind from 250 degrees in X-Plane's custom
weather, the wave at 3 m/s and "Wave from X-Plane's weather" on: a steep wave day (30 kt at 13000
ft, 60 kt at 18000 ft) and test J's (26 kt at 11000 ft to 50 kt at 25000 ft), both trapped, an even
one (30 kt from 13000 ft up, nothing to trap it: rising), and a light one (20 kt at 25000 ft). In each the plugin's verdict (`wave/kind`, its wavelength and share) is set against
the engine's own, worked out here from the temperatures and winds X-Plane gives at the aircraft:
trapped, going up over the ridge, none. --look then starts on the steep day's first band, flying
along it with the training markers on, counts the band marks, and leaves the sim paused for a
screenshot.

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
)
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


def start(api, day, x=7000.0, heading=70.0, markers=0):
    lat, lon = band_point(x)
    wind = [(ft, kt, 250.0, 0.0) for ft, kt in day]
    air_start(api, 4500.0, 110.0, heading, lat, lon, weather(lat, lon, 1250.0, wind=wind))
    unpause(api)
    api.set(G + "thermals_enabled", 0)
    api.set(G + "wave_weather", 1)
    api.set(G + "markers_enabled", markers)
    api.set(G + "wave_ms", 3.0)
    time.sleep(7.0)  # the wind and the air are read every 5 s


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


def main():
    look = "--look" in sys.argv[1:]
    api = XPlaneWebAPI(timeout=120.0)
    ok = True
    for name, day, expected in ([] if look else DAYS):
        start(api, day)
        kind = int(api.get(G + "wave/kind"))
        lam = api.get(G + "wave/wavelength_m")
        share = api.get(G + "wave/share")
        model = engine_verdict(api)
        mkind = 0 if not model.active else (1 if model.kind == "trapped" else 2)
        good = kind == mkind == expected and abs(lam - model.wavelength_m) < 50.0 and abs(share - model.share) < 0.02
        ok &= good
        print(f"{name}: plugin {KINDS[kind]}, {lam / 1000:.1f} km, share {share:.2f}; engine {KINDS[mkind]}, "
              f"{model.wavelength_m / 1000:.1f} km, share {model.share:.2f}: {model.describe()} "
              f"{'PASS' if good else 'FAIL'}", flush=True)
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
