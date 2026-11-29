"""Check X-Plane's sky after the audit of 2026-11-29: the pilot's thermal rate across new flights,
the view from above, and the weather lab's cloud tops.

Usage (X-Plane running, xp-gliding installed; for the last part the weather lab too,
`tools/wxlab/run_wx.py install`):
    python tools/testpilot/check_xpsky_guard.py [--only TEXT]

1. rate 400: an air start of the ASK 21 with a cumulus layer and 400 ft/min; the plugin holds
   X-Plane's rate at 0 and must say 400.
2. same weather: a new flight 30 km away with no weather in the request, so X-Plane keeps the
   weather and the guard's 0 in it; the plugin must still say 400 (it said "not set" before).
3. new weather, rate 0: a new flight with another cumulus layer and 0; the plugin must say "not set".
4. view: the view from above on, X-Plane's view type, off; on again, then a new flight gives it back.
5. lab tops: the weather lab's dump has the cloud layers' tops (`alt_top`).

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))

from airstart import ASK21, KHOB, PAYLOAD_KG, air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
LOG = os.path.join(XPLANE, "XPPython3Log.txt")
DUMPS = os.path.join(XPLANE, "Output", "xp-gliding", "wxlab")
FT = 0.3048
P = "xp_gliding/xpsky/"


def log_length():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return len(f.read().splitlines())


def log_since(mark, needle):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return [line for line in f.read().splitlines()[mark:] if needle in line]


def wait_loaded(api):
    for _ in range(60):
        time.sleep(1.0)
        try:
            api.get("sim/weather/region/thermal_rate_ms")
            return
        except (RuntimeError, KeyError, OSError):
            continue
    raise TimeoutError("flight did not load within 60 s")


def read(api, label, expect):
    mark = log_length()
    reads = api.get(P + "reads")
    api.command("xp_gliding/xpsky/read")
    for _ in range(20):
        time.sleep(0.5)
        if api.get(P + "reads") > reads:
            break
    time.sleep(1.0)
    rate = api.get(P + "thermal_rate_ms")
    ok = abs(rate - expect) < 0.01
    print(f"  {'PASS' if ok else 'FAIL'} {label}: said {rate:.3f} m/s (expected {expect:.3f}); "
          f"X-Plane's rate now {api.get('sim/weather/region/thermal_rate_ms'):.3f}, "
          f"saved {api.get('xp_gliding/native_saved_ms'):.3f}, "
          f"cover {api.get('sim/weather/region/cloud_coverage_percent')[0]:.2f}", flush=True)
    for line in log_since(mark, "X-Plane's weather:"):
        print("    " + line.split("X-Plane's weather: ", 1)[1], flush=True)
    return ok


def new_flight_same_weather(api, lat, lon, msl_m):
    """A new flight with no weather in the request: X-Plane keeps what it has."""
    api.start_flight({
        "aircraft": {"path": ASK21},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
        "lle_air_start": {"latitude": lat, "longitude": lon, "elevation_in_meters": msl_m,
                          "heading_true": 90.0, "speed_in_meters_per_second": 25.0},
    })
    wait_loaded(api)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    results = []
    try:
        if args.only in "rate 400 same weather new weather":
            print("== rate 400", flush=True)
            wx = weather(lat, lon, elev, clouds=(("cumulus", 0.3, 1800.0 / FT, 2600.0 / FT),), thermal_fpm=400.0)
            air_start(api, elev + 1200.0, 90.0, 90.0, lat, lon, wx=wx, thermal_ms=None, settle_s=0.0)
            api.command("sim/operation/pause_on")
            time.sleep(10.0)
            results.append(read(api, "rate 400", 2.032))
            held = (api.get("sim/weather/region/thermal_rate_ms"), api.get("sim/weather/aircraft/thermal_rate_ms"))
            api.set("xp_gliding/thermals_enabled", 0)
            time.sleep(2.0)
            back = (api.get("sim/weather/region/thermal_rate_ms"), api.get("sim/weather/aircraft/thermal_rate_ms"))
            api.set("xp_gliding/thermals_enabled", 1)
            time.sleep(2.0)
            again = (api.get("sim/weather/region/thermal_rate_ms"), api.get("xp_gliding/native_saved_ms"))
            ok = held == (0.0, 0.0) and abs(back[0] - 2.032) < 0.01 and abs(back[1] - 2.032) < 0.01 \
                and again[0] == 0.0 and abs(again[1] - 2.032) < 0.01
            print(f"  {'PASS' if ok else 'FAIL'} held at once: region and aircraft {held}; thermals off "
                  f"{back}; on again {again} (region, saved)", flush=True)
            results.append(ok)

            print("== same weather, a new flight 30 km east", flush=True)
            new_flight_same_weather(api, lat, lon + 0.32, elev + 1200.0)
            api.command("sim/operation/pause_on")
            time.sleep(10.0)
            results.append(read(api, "same weather", 2.032))

            print("== new weather, rate 0", flush=True)
            wx = weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),), thermal_fpm=0.0)
            air_start(api, elev + 1200.0, 90.0, 90.0, lat, lon, wx=wx, thermal_ms=None, settle_s=0.0)
            api.command("sim/operation/pause_on")
            time.sleep(10.0)
            results.append(read(api, "new weather, rate 0", 0.0))

        if args.only in "view":
            print("== view from above", flush=True)
            api.command("sim/operation/pause_off")
            before = api.get("sim/graphics/view/view_type")
            api.command("xp_gliding/view/from_above")
            time.sleep(3.0)
            on, during = api.get("xp_gliding/view/from_above_on"), api.get("sim/graphics/view/view_type")
            time.sleep(3.0)
            still = api.get("xp_gliding/view/from_above_on")
            api.command("xp_gliding/view/from_above")
            time.sleep(2.0)
            off, after = api.get("xp_gliding/view/from_above_on"), api.get("sim/graphics/view/view_type")
            ok = on == 1 and still == 1 and off == 0 and after == before
            print(f"  {'PASS' if ok else 'FAIL'} on/off: held {on}, after 3 s {still}, off {off}; "
                  f"view type {before} -> {during} -> {after}", flush=True)
            results.append(ok)
            api.command("xp_gliding/view/from_above")
            time.sleep(2.0)
            held = api.get("xp_gliding/view/from_above_on")
            new_flight_same_weather(api, lat, lon, elev + 1200.0)
            time.sleep(3.0)
            gone = api.get("xp_gliding/view/from_above_on")
            ok = held == 1 and gone == 0
            print(f"  {'PASS' if ok else 'FAIL'} a new flight gives it back: held {held}, after {gone}; "
                  f"view type {api.get('sim/graphics/view/view_type')}", flush=True)
            results.append(ok)

        if args.only in "lab tops":
            print("== weather lab tops", flush=True)
            tag = int(time.time()) % 100000
            api.set("xpg_wxlab/grid_n", 3.0)
            api.set("xpg_wxlab/grid_km", 10.0)
            api.set("xpg_wxlab/dump", tag)
            path = os.path.join(DUMPS, f"wx_{tag}.json")
            for _ in range(30):
                time.sleep(1.0)
                if os.path.exists(path):
                    break
            time.sleep(1.0)
            with open(path, encoding="utf-8") as f:
                dump = json.load(f)
            layers = [layer for s in dump["samples"] if s["info"] for layer in s["info"]["cloud_layers"]
                      if (layer.get("coverage") or 0.0) > 0.02]
            tops = [layer.get("alt_top") for layer in layers]
            ok = bool(layers) and all(isinstance(t, (int, float)) for t in tops)
            print(f"  {'PASS' if ok else 'FAIL'} {len(layers)} layers with cover; tops "
                  f"{sorted(set(round(t) for t in tops if isinstance(t, (int, float))))[:5]} "
                  f"(bases {sorted(set(round(layer['alt_base']) for layer in layers))[:5]})", flush=True)
            results.append(ok)
            for old in glob.glob(path):
                os.remove(old)
    finally:
        api.command("sim/operation/pause_on")
    print(f"{sum(results)} of {len(results)} passed", flush=True)


if __name__ == "__main__":
    main()
