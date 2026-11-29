"""Check X-Plane's sky, stage 1: the plugin reads the weather set in X-Plane and says it back.

Usage (X-Plane running, xp-gliding installed):
    python tools/testpilot/check_xpsky.py [--only TEXT]

For each case: an air start of the ASK 21 (a glider, so the plugin holds X-Plane's thermal rate at
0 and must report the one it saved), the weather set through the Flight Initialization API or a
preset written to `sim/weather/region/weather_preset`, the sim paused, then the command
`xp_gliding/xpsky/read` and what the plugin published: its datarefs and the two lines it wrote to
XPPython3Log.txt, printed beside what was set. Measurement tool, not part of the plugin.
License: GPL-3.0-or-later.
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
SANTIAGO = (-33.46, -70.55, 560.0)
FT = 0.3048
P = "xp_gliding/xpsky/"


def cases():
    lat, lon, elev = KHOB
    wind = tuple((alt / FT, 15.0, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0))
    return (
        ("cumulus 40% at 2500-3500 m, calm, rate 0", KHOB,
         weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),))),
        ("cumulus 30% at 1800-2600 m, 15 kt from 250, rate 400 ft/min", KHOB,
         weather(lat, lon, elev, wind=wind, clouds=(("cumulus", 0.3, 1800.0 / FT, 2600.0 / FT),), thermal_fpm=400.0)),
        ("cumulus 40% at 2500 m and stratus 80% at 4500 m", KHOB,
         weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),
                                         ("stratus", 0.8, 4500.0 / FT, 5000.0 / FT)))),
        ("cumulus 80% at 1300-2000 m (too much, base low)", KHOB,
         weather(lat, lon, elev, clouds=(("cumulus", 0.8, 1300.0 / FT, 2000.0 / FT),))),
        ("preset VFR Scattered (2)", KHOB, 2),
        ("Santiago, real weather", SANTIAGO, "use_real_weather"),
    )


def log_lines(after):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    return [line for line in lines[after:] if "X-Plane's weather:" in line]


def log_length():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return len(f.read().splitlines())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    try:
        for label, (la, lo, el), wx in cases():
            if args.only not in label:
                continue
            print(f"== {label}", flush=True)
            preset = wx if isinstance(wx, int) else None
            air_start(api, el + 1200.0, 90.0, 90.0, la, lo, wx=None if preset is not None else wx,
                      thermal_ms=None, settle_s=0.0)
            api.command("sim/operation/pause_on")
            if preset is not None:
                api.set("sim/weather/region/weather_preset", preset)
                time.sleep(70.0)  # clouds take about a minute to change
            else:
                time.sleep(40.0 if wx == "use_real_weather" else 10.0)
            mark = log_length()
            reads = api.get(P + "reads")
            api.command("xp_gliding/xpsky/read")
            for _ in range(20):
                time.sleep(0.5)
                if api.get(P + "reads") > reads:
                    break
            time.sleep(1.0)
            print(f"  published: base {api.get(P + 'base_agl_m'):.0f} m above the ground, "
                  f"cover {api.get(P + 'cover'):.2f}, rate {api.get(P + 'thermal_rate_ms'):.3f} m/s, "
                  f"issues {api.get(P + 'issues')}; X-Plane's rate now "
                  f"{api.get('sim/weather/region/thermal_rate_ms'):.3f}, saved "
                  f"{api.get('xp_gliding/native_saved_ms'):.3f}", flush=True)
            for line in log_lines(mark):
                print("  " + line.split("X-Plane's weather: ", 1)[1], flush=True)
    finally:
        api.command("sim/operation/pause_on")


if __name__ == "__main__":
    main()
