"""Check the tug's *Towards the clouds* in X-Plane's sky (the plugin installed, X-Plane running).

Usage:
    python tools/testpilot/check_xpsky_tow.py --out FILE.csv [--level 2] [--seconds 150] [--cover 0.4]

Starts the ASK 21 on runway 01 at Tobalaba behind X-Plane's tug under a cumulus layer (2500-3500 m
MSL, calm, 14:00), sets X-Plane's sky at the level and the clouds route through the plugin's
datarefs, and waits for the plugin's first map of X-Plane's clouds (`xpsky/map_sweeps`). Then asks
the plugin for its thermals (`debug/write_thermals`), releases the brake and follows the tug for
--seconds, watching where it goes: the tug is to fly to a thermal a cloud spot fired, not straight
out, and circle it. X-Plane's frame time (`frame_rate_period`) and the plugin's own are watched
through the roll and climb, when the launch loops and X-Plane's cloud map both run (Gemini's audit,
2026-12-05). The kind of flight, route and release height are put back as they were.
Test tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import atexit
import csv
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import ASK21, PAYLOAD_KG, weather  # noqa: E402
from check_launches import fly  # noqa: E402
from pilot import AGL, BETA, IAS, KT_TO_KMH, LAT, LON, OVERRIDES, P, PAUSED, PHI, Q, THETA, release  # noqa: E402
from probe_tug_winch import GX, GY, GZ, PSI, SCTB, TOWING, TUG, TX, TY, TZ  # noqa: E402
from xpweb import XPlaneStream, XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.tug import ROUTE_CHOICES  # noqa: E402
from xp_gliding.engine import tug as T  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
THERMALS = os.path.join(XPLANE, "Output", "xp-gliding", "thermals.json")
G = "xp_gliding/"
LEVEL, ROUTE, RELEASE_M = G + "xpsky_level", G + "tow/route_choice", G + "tow_release_m"
SWEEPS, SPOTS = G + "xpsky/map_sweeps", G + "xpsky/cloud_spots"
TUG_PHASE, TUG_H = G + "tug/phase", G + "tug/height_m"
FRAME_US, FRAME_US_MAX, TOW_US = G + "frame_us", G + "frame_us_max", G + "tow/frame_us"
SAG, SPAN = G + "tow/sag_m", G + "tow/span_m"  # our rope's hang and its ends' distance
PERIOD = "sim/operation/misc/frame_rate_period"
FT = 0.3048
BASE_M, TOP_M = 2500.0, 3500.0


def start(api, cover):
    lat, lon, elev = SCTB
    api.start_flight({
        "aircraft": {"path": ASK21},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
        "runway_start": {"airport_id": "SCTB", "runway": "01", "tow_type": "tug", "tow_aircraft": {"path": TUG}},
        "local_time": {"day_of_year": 305, "time_in_24_hours": 14.0},
        "weather": weather(lat, lon, elev, clouds=(("cumulus", cover, BASE_M / FT, TOP_M / FT),)),
    })
    for _ in range(90):
        time.sleep(1.0)
        try:
            api.get(TOWING)
            break
        except (RuntimeError, KeyError, OSError):
            continue
    else:
        raise TimeoutError("flight did not load within 90 s")
    time.sleep(8.0)
    if api.get(PAUSED):
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def offset_m(lat0, lon0, lat, lon):
    """(east, north) m of (lat, lon) from (lat0, lon0), flat over a few km."""
    r = 6371000.0
    return (math.radians(lon - lon0) * r * math.cos(math.radians(lat0)), math.radians(lat - lat0) * r)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--level", type=int, default=2)
    parser.add_argument("--seconds", type=float, default=150.0)
    parser.add_argument("--cover", type=float, default=0.4)
    parser.add_argument("--map-wait", type=float, default=240.0)
    args = parser.parse_args(argv)
    api = XPlaneWebAPI(timeout=30.0)
    start(api, args.cover)  # the plugin's datarefs are seen through the web API once a flight is up
    before = {name: api.get(name) for name in (LEVEL, ROUTE, RELEASE_M)}

    def put_back():
        for name, value in before.items():
            try:
                api.set(name, value)
            except Exception as exc:  # X-Plane gone: nothing to put back
                print(f"could not put {name} back: {exc}", flush=True)

    api.set(LEVEL, args.level)
    api.set(ROUTE, ROUTE_CHOICES.index("clouds"))
    api.set(RELEASE_M, 1500.0)  # never reached in the run: the tug keeps towing
    atexit.register(put_back)
    sweeps0 = api.get(SWEEPS)
    t0 = time.monotonic()
    while api.get(SWEEPS) <= sweeps0:
        if time.monotonic() - t0 > args.map_wait:
            raise SystemExit(f"FAIL: no map of X-Plane's clouds within {args.map_wait:.0f} s")
        time.sleep(2.0)
    time.sleep(3.0)  # its thermals placed and in use
    print(f"map after {time.monotonic() - t0:.0f} s: {api.get(SPOTS)} cells with cloud", flush=True)
    api.command(G + "debug/write_thermals")
    time.sleep(1.0)
    with open(THERMALS, encoding="utf-8") as f:
        sky = json.load(f)
    spots = [th for th in sky["thermals"] if th["spot"]]
    print(f"{len(sky['thermals'])} thermals within 15 km, {len(spots)} from cloud spots", flush=True)

    names = (AGL, IAS, PSI, LAT, LON, GX, GY, GZ, TX, TY, TZ, TOWING, TUG_PHASE, TUG_H, PERIOD,
             FRAME_US, FRAME_US_MAX, TOW_US, THETA, PHI, Q, P, BETA, SAG, SPAN)
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    time.sleep(1.0)
    v, _ = stream.snapshot()
    runway = v[PSI]
    tug_start = (v[TX], v[TZ])
    lat0, lon0, gx0, gz0 = v[LAT], v[LON], v[GX], v[GZ]
    atexit.register(release, api)
    stream.set_many({name: 1 for name in OVERRIDES})
    time.sleep(2.0)
    api.command("sim/flight_controls/park_brake_release")
    rows, next_print, t_start, airborne = [], 0.0, time.monotonic(), False
    worst_ms = 0.0
    while True:
        time.sleep(0.02)
        now = time.monotonic() - t_start
        v, _ = stream.snapshot()
        airborne = airborne or v[AGL] > 1.0
        bearing = math.degrees(math.atan2(v[TX] - v[GX], -(v[TZ] - v[GZ])))
        theta = (None if v[IAS] * KT_TO_KMH < 70.0 else 10.0) if not airborne else \
            max(-12.0, min(12.0, 3.0 + 0.4 * (v[TY] + 2.0 - v[GY])))
        stream.set_many(fly(v, bearing if airborne else runway, theta))
        period_ms = v[PERIOD] * 1000.0
        if now > 3.0:
            worst_ms = max(worst_ms, period_ms)
        east, north = v[TX] - tug_start[0], -(v[TZ] - tug_start[1])
        phase = int(v[TUG_PHASE])
        rows.append([round(now, 2), phase, round(v[TUG_H], 1), round(east, 1), round(north, 1),
                     round(v[AGL], 1), round(period_ms, 2), round(v[FRAME_US]), round(v[TOW_US]),
                     round(v[SAG], 2), round(v[SPAN], 2)])
        if now >= next_print:
            next_print += 5.0
            print(f"{now:5.1f}s tug {T.PHASE_NAMES[phase] if phase >= 0 else '-':8s} h {v[TUG_H]:6.1f} m "
                  f"at {east:7.0f} E {north:7.0f} N | glider agl {v[AGL]:6.1f} | frame {period_ms:5.1f} ms "
                  f"(plugin {v[FRAME_US]:5.0f} us, tow {v[TOW_US]:4.0f} us) | rope hangs {v[SAG]:4.2f} m over {v[SPAN]:5.1f}",
                  flush=True)
        if now > args.seconds or (now > 5.0 and phase < 0) or not v[TOWING] and now > 10.0:
            break
    stream.close()
    api.command("sim/flight_controls/glider_tow_release")
    # Where the tug went, against the thermals: the tug's start on the map from the glider's.
    tlat = lat0 + math.degrees((-(tug_start[1] - gz0)) / 6371000.0)
    tlon = lon0 + math.degrees((tug_start[0] - gx0) / (6371000.0 * math.cos(math.radians(lat0))))
    places = [offset_m(tlat, tlon, th["lat"], th["lon"]) for th in spots]
    end = rows[-1][0]
    last = [r for r in rows if r[0] >= end - 40.0]  # the last 40 s: circling, if it got there

    def gap_of(r):
        return min((math.hypot(r[3] - e, r[4] - n) for e, n in places), default=math.inf)

    gap = max(gap_of(r) for r in last)  # how far from its nearest spot thermal it strayed
    straight = math.radians(runway)
    off_line = max(abs(r[3] * math.cos(straight) - r[4] * math.sin(straight)) for r in rows)
    print(f"the tug strayed at most {off_line:.0f} m from the runway's line; in the last 40 s it stayed "
          f"within {gap:.0f} m of a spot thermal", flush=True)
    print(f"worst frame {worst_ms:.1f} ms (60 fps is 16.7)", flush=True)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "phase", "tug_h", "tug_e", "tug_n", "agl", "frame_ms", "plugin_us", "tow_us", "sag_m", "span_m"])
        w.writerows(rows)
    ok = gap < 800.0  # it circles at 350 m once within 600 m
    print(("PASS" if ok else "FAIL") + f": the tug {'circles' if ok else 'does not circle'} a cloud spot's thermal",
          flush=True)
    release(api)
    put_back()


if __name__ == "__main__":
    main()
