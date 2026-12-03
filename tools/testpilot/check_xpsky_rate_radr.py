"""Check two fixes of ChatGPT's audit of X-Plane's sky (2026-12-03) in X-Plane: a cloud map at a
low frame rate, and a thermal rate set in flight.

Usage (X-Plane running at a low frame rate, e.g. launched with `--lock_fr=10`; xp-gliding installed):
    python tools/testpilot/check_xpsky_rate_radr.py [--wait S]

The ASK 21 started over Hobbs at 14:00 local under cumulus 0.4 at 2500-3500 m MSL, calm, thermal rate
200 ft/min, X-Plane's sky medium. It waits for the plugin's first cloud map
(`xp_gliding/xpsky/map_sweeps`) and says how long the sweep took at the frame rate X-Plane runs at
(a 40 s limit cut it under about 18 fps). Then it sets the region's thermal rate to 400 ft/min, as
the weather window would, written at once (`update_immediately`), and waits for the plugin's plan
to take it with no new sky (the weather not read again as the pilot's change): X-Plane reads a
region write back old until its next weather update, 25-45 s and more (54 s on 2026-12-03).
The weather's own second reading, 90 s after the first, asks for a new map meanwhile.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))

from airstart import KHOB, air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
LOG = os.path.join(XPLANE, "XPPython3Log.txt")
FT = 0.3048
FPM = FT / 60.0
G = "xp_gliding/"


def log_length():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return len(f.read().splitlines())


def log_since(mark):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return [line for line in f.read().splitlines()[mark:] if "[xp-gliding]" in line]


def wait(check, limit_s, step_s=1.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        if check():
            return time.monotonic() - t0
        time.sleep(step_s)
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", type=float, default=150.0)
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    wx = weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),), thermal_fpm=200.0)
    passed = []
    try:
        air_start(api, elev + 900.0, 90.0, 90.0, lat, lon, wx=wx, hour=14.0, thermal_ms=None, settle_s=0.0)
        mark = log_length()
        sweeps = api.get(G + "xpsky/map_sweeps")
        api.set(G + "xpsky_level", 2)
        api.command("sim/operation/pause_off")
        took = wait(lambda: api.get(G + "xpsky/map_sweeps") > sweeps and api.get(G + "xpsky/cloud_spots") > 0,
                    args.wait)
        fps = 1.0 / max(api.get("sim/operation/misc/frame_rate_period"), 1e-6)
        ok = took is not None
        passed.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} cloud map at {fps:.0f} fps: "
              f"{'none' if took is None else f'in use {took:.0f} s after the sky was chosen'}", flush=True)
        rate0 = api.get(G + "xpsky/thermal_rate_ms")
        api.set("sim/weather/region/thermal_rate_ms", 400.0 * FPM)
        api.set("sim/weather/region/update_immediately", 1)
        took = wait(lambda: abs(api.get(G + "xpsky/thermal_rate_ms") - 400.0 * FPM) < 0.01, 90.0)
        held = api.get("sim/weather/region/thermal_rate_ms")
        new_sky = any("the pilot changed" in line for line in log_since(mark))
        ok = took is not None and abs(rate0 - 200.0 * FPM) < 0.01 and held == 0.0 and not new_sky
        passed.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} rate {rate0 / FPM:.0f} ft/min, set to 400 in flight: "
              f"{'not taken' if took is None else f'taken in {took:.0f} s'}, X-Plane's held at {held:.3f}, "
              f"{'a new sky' if new_sky else 'no new sky'}", flush=True)
        for line in log_since(mark):
            print("    " + line.split("[xp-gliding] ", 1)[1], flush=True)
    finally:
        api.command("sim/operation/pause_on")
    print(f"{sum(passed)} of {len(passed)} passed", flush=True)


if __name__ == "__main__":
    main()
