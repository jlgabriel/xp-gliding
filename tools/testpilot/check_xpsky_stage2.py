"""Check X-Plane's sky, stage 2: the third kind of flight lays its thermals out in the weather.

Usage (X-Plane running, xp-gliding installed):
    python tools/testpilot/check_xpsky_stage2.py [--only TEXT]

Each case: an air start of the ASK 21 at Hobbs at 14:00 local with the weather set through the
Flight Initialization API, X-Plane's sky chosen at a level (`xp_gliding/xpsky_level`), 20 s of
flight, then what the plugin uses: the depth, the strength, the thermals around, how many of our
clouds (none), the lines it wrote to XPPython3Log.txt. Then back to a normal flight. Measurement
tool, not part of the plugin. License: GPL-3.0-or-later.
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
G = "xp_gliding/"


def log_length():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return len(f.read().splitlines())


def log_since(mark):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return [line for line in f.read().splitlines()[mark:] if "[xp-gliding]" in line]


def cases():
    lat, lon, elev = KHOB
    wind = tuple((alt / FT, 12.0, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0))
    return (
        ("medium, cumulus 30% at 2600 m, 400 ft/min", 2,
         weather(lat, lon, elev, wind=wind, clouds=(("cumulus", 0.3, 2600.0 / FT, 3600.0 / FT),),
                 thermal_fpm=400.0), 2600.0),
        ("high, cumulus 40% at 2000 m, rate 0", 3,
         weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2000.0 / FT, 3000.0 / FT),)), 2000.0),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    passed = total = 0
    try:
        for label, level, wx, base_msl in cases():
            if args.only not in label:
                continue
            print(f"== {label}", flush=True)
            air_start(api, elev + 900.0, 90.0, 90.0, lat, lon, wx=wx, hour=14.0, thermal_ms=None, settle_s=0.0)
            mark = log_length()
            api.set(G + "xpsky_level", level)
            api.command("sim/operation/pause_off")
            time.sleep(20.0)
            api.command("sim/operation/pause_on")
            zi, wstar, alive = api.get(G + "day/zi_m"), api.get(G + "day/wstar_ms"), api.get(G + "thermals_alive")
            core, clouds = api.get(G + "nearest/core_ms"), api.get(G + "clouds/count")
            base_agl = min(max(base_msl - elev, 1000.0), 3500.0)  # the heights the engine flies
            ok = abs(zi * 0.75 - base_agl) < 30.0 \
                and alive > 10 and clouds == 0 and wstar > 0.5 \
                and api.get("sim/weather/region/thermal_rate_ms") == 0.0
            total += 1
            passed += ok
            print(f"  {'PASS' if ok else 'FAIL'} zi {zi:.0f} m (base {base_agl:.0f} m above the ground), "
                  f"w* now {wstar:.2f} m/s, {alive} thermals alive, nearest core {core:.2f} m/s, "
                  f"our clouds {clouds}, X-Plane's rate {api.get('sim/weather/region/thermal_rate_ms'):.3f}",
                  flush=True)
            for line in log_since(mark):
                print("    " + line.split("[xp-gliding] ", 1)[1], flush=True)
        api.set(G + "xpsky_level", 0)
    finally:
        api.command("sim/operation/pause_on")
    print(f"{passed} of {total} passed", flush=True)


if __name__ == "__main__":
    main()
