"""Check in X-Plane that a weather the pilot edits in flight in the weather window keeps the
pilot's thermal rate: the window shows the guard's 0 and gives it back with the rest (Juan Luis's
flight, 2026-12-06: changing only the wind lost 400 ft/min). Before, after Gemini's audit of
2026-12-03, such a weather was checked to bring no rate.

Usage (X-Plane running, xp-gliding installed):
    python tools/testpilot/check_xpsky_new_weather_rate.py [--wait S]

The ASK 21 started over Hobbs at 14:00 local under cumulus 0.4 at 2500-3500 m MSL, calm, thermal rate
200 ft/min, X-Plane's sky medium. Once the plugin has read the weather (the rate said as 200), the
cumulus layer's base is moved to 3000 m in the region's weather, as the weather window would, with
the region's rate left as the guard holds it, 0, and written at once (`update_immediately`). The
plugin must take it as the pilot's change, read the weather again once it holds at the aircraft,
and still say 200 ft/min.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))

from airstart import KHOB, air_start, weather  # noqa: E402
from check_xpsky_rate_radr import log_length, log_since, wait  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

FT = 0.3048
FPM = FT / 60.0
G = "xp_gliding/"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", type=float, default=360.0)
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    wx = weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),), thermal_fpm=200.0)
    passed = []
    try:
        air_start(api, elev + 900.0, 90.0, 90.0, lat, lon, wx=wx, hour=14.0, thermal_ms=None, settle_s=0.0)
        mark = log_length()
        api.set(G + "xpsky_level", 2)
        api.command("sim/operation/pause_off")
        took = wait(lambda: abs(api.get(G + "xpsky/thermal_rate_ms") - 200.0 * FPM) < 0.01, 60.0)
        ok = took is not None
        passed.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} the weather read with its rate, 200 ft/min", flush=True)
        time.sleep(10.0)  # the plugin has taken the weather's fingerprint
        bases = api.get("sim/weather/region/cloud_base_msl_m")
        api.set("sim/weather/region/cloud_base_msl_m", [3000.0] + list(bases[1:]))
        api.set("sim/weather/region/update_immediately", 1)
        t0, seen = time.monotonic(), {}

        def done():
            now = time.monotonic() - t0
            for line in log_since(mark):
                for what in ("the pilot changed", "a new sky"):
                    if what in line and what not in seen:
                        seen[what] = now
                        print(f"    {now:.0f} s: {what}", flush=True)
            return "a new sky" in seen

        took = wait(done, args.wait, step_s=2.0)
        time.sleep(10.0)  # past the guard's next look
        rate = api.get(G + "xpsky/thermal_rate_ms")
        lines = log_since(mark)
        changed = any("the pilot changed" in line for line in lines)
        kept = abs(rate - 200.0 * FPM) < 0.01
        ok = took is not None and changed and kept
        passed.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} the base moved in flight with the window's 0: "
              f"rate {rate / FPM:.0f} ft/min, "
              f"{'seen as the pilot change' if changed else 'not seen as a change'}, "
              f"{'not read again' if took is None else f'read again after {took:.0f} s'}", flush=True)
        for line in lines:
            print("    " + line.split("[xp-gliding] ", 1)[1], flush=True)
    finally:
        api.command("sim/operation/pause_on")
    print(f"{sum(passed)} of {len(passed)} passed", flush=True)


if __name__ == "__main__":
    main()
