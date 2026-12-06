"""Check the tug's *Towards the clouds* in X-Plane's sky (the plugin installed, X-Plane running).

Usage:
    python tools/testpilot/check_xpsky_tow.py --out FILE.csv [--level 2] [--seconds 360] [--cover 0.4] [--turn 360]
        [--wind KT] [--wind-from DEG]

Starts the ASK 21 on runway 01 at Tobalaba behind X-Plane's tug under a cumulus layer (2500-3500 m
MSL, 14:00; calm, or --wind knots from --wind-from at every height), sets X-Plane's sky at the
level and the clouds route through the plugin's datarefs, and waits for the plugin's first map of
X-Plane's clouds (`xpsky/map_sweeps`). Then releases the brake and follows the tug for --seconds at
most, watching where it goes: the tug is to lift off, fly to a thermal under X-Plane's clouds, not
straight out, and circle the one it flies to all the way round (`--turn` degrees, swept round it
without leaving `CIRCLING_M`). The plugin's thermals and the one the tug flies to
(`debug/write_thermals`: their `thermal_key`, lat, lon and birth, as the tug tells them) are asked
for every `REFRESH_S` through the tow, each placed where it is over the ground then and moving on
between asks as it moved since the last: a thermal of a later cloud map counts as one of the first,
and in a wind the circle is measured round the thermal as it drifts. A tug that takes another
thermal starts its circle from nothing: degrees round two thermals never add up. Asked once before
the tow, a thermal born after it was never one the check knew of (ChatGPT's review of 3675a6a,
2026-12-05). The plugin's count of the tug's changes of thermal (`tug/target_changes`) is read
every frame: once it moves, no degree counts until an ask made at that count says which thermal
the tug flies to now. Asked every 10 s alone, the check went on round the thermal the tug had
left, up to 10 s of it, and passed 335 degrees as 360; and one taken and left again between two
asks was never seen (ChatGPT's review of 09e4d53, 2026-12-06). Being near one is not enough: a
tug parked on the runway near a thermal passed (ChatGPT's review, 2026-12-05). The thermal gone
round must be one X-Plane's cloud map fired: passing round another said nothing of X-Plane's sky
(the same review of 09e4d53). The run ends once the tug has gone round; exit status 1 if it has
not. At Tobalaba the tug turns to its cloud at 120 m, about 85 s after the
brake, and goes round it in about 80 s; X-Plane's clouds differ from launch to launch, and its cloud
was 1.9 km away one run (there near 150 s), 3.7 km another (near 235 s) and 10.1 km a third (not
there by 360 s: a longer --seconds for that). X-Plane's frame time (`frame_rate_period`) and the plugin's own are watched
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
TUG_PHASE, TUG_H, TUG_CHANGES = G + "tug/phase", G + "tug/height_m", G + "tug/target_changes"
FRAME_US, FRAME_US_MAX, TOW_US = G + "frame_us", G + "frame_us_max", G + "tow/frame_us"
SAG, SPAN = G + "tow/sag_m", G + "tow/span_m"  # our rope's hang and its ends' distance
PERIOD = "sim/operation/misc/frame_rate_period"
CIRCLING_M = 1000.0  # round a thermal within this: the tug circles at 350 m once within 600 m
AIRBORNE_M = 30.0  # the tug's height over the runway that counts as flying
REFRESH_S = 10.0  # the plugin's thermals asked for again this often through the tow
READ_AFTER_S = 1.0  # and read this long after asking, the stick flown meanwhile
FT = 0.3048
BASE_M, TOP_M = 2500.0, 3500.0


def start(api, cover, wind_kt=0.0, wind_from=10.0):
    lat, lon, elev = SCTB
    # The same wind low and high: X-Plane eases between its layers.
    wind = (((elev / FT + 1000.0, wind_kt, wind_from, 0.0), (TOP_M / FT + 2000.0, wind_kt, wind_from, 0.0))
            if wind_kt > 0.0 else ())
    api.start_flight({
        "aircraft": {"path": ASK21},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
        "runway_start": {"airport_id": "SCTB", "runway": "01", "tow_type": "tug", "tow_aircraft": {"path": TUG}},
        "local_time": {"day_of_year": 305, "time_in_24_hours": 14.0},
        "weather": weather(lat, lon, elev, wind=wind, clouds=(("cumulus", cover, BASE_M / FT, TOP_M / FT),)),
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


def read_thermals(since):
    """The plugin's thermals.json if written since this wall clock time (a second's slack), else None."""
    try:
        if os.path.getmtime(THERMALS) < since - 1.0:
            return None
        with open(THERMALS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def thermal_places(sky, lat0, lon0):
    """({key: (east, north)} of the thermals in a thermals.json, from (lat0, lon0); the spot
    thermals' keys; the tug's thermal's key or None; the tug's count of changes of thermal when
    written). A key is the plugin's `thermal_key`."""
    places = {tuple(th["key"]): offset_m(lat0, lon0, th["lat"], th["lon"]) for th in sky["thermals"]}
    spots = {tuple(th["key"]) for th in sky["thermals"] if th["spot"]}
    target = sky.get("tug_target")
    return places, spots, None if target is None else tuple(target), sky["tug_target_changes"]


class Sweep:
    """How far round the thermal it flies to the tug has gone, in degrees, without leaving
    `CIRCLING_M` of it: the bearing from the thermal to the tug, its changes summed, from zero
    again whenever the tug is farther, on the ground, or takes another thermal. A straight line
    past a thermal sweeps less than 180. Thermals are told by their key and placed as they are
    asked for (`place`), new ones added: between asks each moves on as it moved from the ask
    before, as it drifts in the wind. Which one the tug flies to is known from an ask (`aim`) only
    while the tug's count of changes of thermal is still the one of that ask (`lose`)."""

    def __init__(self):
        self.places = {}  # key: (east, north, east m/s, north m/s, when placed)
        self.target = None  # the key of the thermal the tug flies to
        self.changes = None  # the tug's count of changes of thermal
        self.known = False  # target is the one of that count
        self.targets = []  # every one it took, in order
        self.bearing = None
        self.swept = 0.0
        self.best = 0.0  # the most round any one it flew to
        self.which = None
        self.first = None  # the keys of the first ask

    def place(self, places, t):
        for key, (e, n) in places.items():
            old = self.places.get(key)
            ve = vn = 0.0
            if old is not None and t > old[4]:
                ve, vn = (e - old[0]) / (t - old[4]), (n - old[1]) / (t - old[4])
            self.places[key] = (e, n, ve, vn, t)
        if self.first is None:
            self.first = set(places)

    def lose(self, changes):
        """The tug's count of changes of thermal is now `changes`: the thermal it flies to is
        unknown, and no degree counts, until an ask of that count tells it (`aim`)."""
        self.changes, self.known = changes, False
        self.target, self.bearing, self.swept = None, None, 0.0

    def aim(self, target, changes):
        """An ask's answer: the tug flew to target (a key, or None) when its count of changes was
        `changes`. Taken only if the count is still that; True if it is news."""
        if changes != self.changes or (self.known and target == self.target):
            return False
        self.target, self.known, self.bearing, self.swept = target, True, None, 0.0
        if target is not None:
            self.targets.append(target)
        return True

    def where(self, key, t):
        e, n, ve, vn, t0 = self.places[key]
        return e + ve * (t - t0), n + vn * (t - t0)

    def add(self, e, n, flying, t=0.0):
        key = self.target
        if key is None or key not in self.places:
            self.bearing, self.swept = None, 0.0
            return
        pe, pn = self.where(key, t)
        if not flying or math.hypot(e - pe, n - pn) > CIRCLING_M:
            self.bearing, self.swept = None, 0.0
            return
        b = math.degrees(math.atan2(e - pe, n - pn))
        if self.bearing is not None:
            self.swept += (b - self.bearing + 180.0) % 360.0 - 180.0
            if abs(self.swept) > self.best:
                self.best, self.which = abs(self.swept), key
        self.bearing = b


def verdict(flew, sweep, turn, spot_keys):
    """(passed, why not): the tug flew and went `turn` degrees round a thermal of X-Plane's cloud
    map (`spot_keys`)."""
    if not flew:
        return False, "never flew"
    if sweep.best < turn:
        return False, f"went only {sweep.best:.0f} of {turn:.0f} degrees round the thermal it flew to"
    if sweep.which not in spot_keys:
        return False, f"went {sweep.best:.0f} degrees round a thermal not of X-Plane's cloud map"
    return True, ""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--level", type=int, default=2)
    parser.add_argument("--seconds", type=float, default=360.0, help="the most to follow the tug")
    parser.add_argument("--cover", type=float, default=0.4)
    parser.add_argument("--map-wait", type=float, default=240.0)
    parser.add_argument("--turn", type=float, default=360.0, help="degrees round one thermal to pass")
    parser.add_argument("--wind", type=float, default=0.0, help="knots, the same at every height")
    parser.add_argument("--wind-from", type=float, default=10.0, help="degrees true; 10 is down runway 01")
    args = parser.parse_args(argv)
    api = XPlaneWebAPI(timeout=30.0)
    start(api, args.cover, args.wind, args.wind_from)  # the plugin's datarefs are seen through the web API once a flight is up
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
    asked = time.time()
    api.command(G + "debug/write_thermals")
    time.sleep(READ_AFTER_S)
    sky = read_thermals(asked)
    if sky is None:
        raise SystemExit(f"FAIL: the plugin wrote no {THERMALS}")
    spots = [th for th in sky["thermals"] if th["spot"]]
    print(f"{len(sky['thermals'])} thermals within 15 km, {len(spots)} from cloud spots", flush=True)

    names = (AGL, IAS, PSI, LAT, LON, GX, GY, GZ, TX, TY, TZ, TOWING, TUG_PHASE, TUG_H, TUG_CHANGES, PERIOD,
             FRAME_US, FRAME_US_MAX, TOW_US, THETA, PHI, Q, P, BETA, SAG, SPAN)
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    time.sleep(1.0)
    v, _ = stream.snapshot()
    runway = v[PSI]
    tug_start = (v[TX], v[TZ])
    lat0, lon0, gx0, gz0 = v[LAT], v[LON], v[GX], v[GZ]
    # The tug's start on the map from the glider's, and the spot thermals from it.
    tlat = lat0 + math.degrees((-(tug_start[1] - gz0)) / 6371000.0)
    tlon = lon0 + math.degrees((tug_start[0] - gx0) / (6371000.0 * math.cos(math.radians(lat0))))
    sweep, flew, next_sweep = Sweep(), False, 0.0
    places, spot_keys, target, changes = thermal_places(sky, tlat, tlon)
    sweep.place(places, time.monotonic())
    sweep.lose(changes)
    sweep.aim(target, changes)
    next_ask, asked = REFRESH_S, None  # asked: (wall clock, monotonic) of an ask not yet read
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
        flying = phase == T.TOWING and v[TUG_H] > AIRBORNE_M
        flew = flew or flying
        if int(v[TUG_CHANGES]) != sweep.changes:
            sweep.lose(int(v[TUG_CHANGES]))
        if asked is None and (now >= next_ask or not sweep.known):  # asked at once when the tug took another
            next_ask = now + REFRESH_S
            asked = (time.time(), time.monotonic())
            api.command(G + "debug/write_thermals")
        elif asked is not None and time.monotonic() - asked[1] >= READ_AFTER_S:
            sky = read_thermals(asked[0])
            if sky is not None:
                places, spots_now, target, changes = thermal_places(sky, tlat, tlon)
                spot_keys |= spots_now
                sweep.place(places, asked[1])
                if sweep.aim(target, changes):
                    print(f"{now:5.1f}s the tug flies to "
                          f"{'no thermal' if target is None else 'a thermal'}"
                          f"{'' if target is None or target in spot_keys else ' not of a cloud spot'}"
                          f" (change {changes})", flush=True)
            asked = None
        if now >= next_sweep:  # twice a second: under 10 degrees round at 350 m
            next_sweep += 0.5
            sweep.add(east, north, flying, time.monotonic())
        if now >= next_print:
            next_print += 5.0
            print(f"{now:5.1f}s tug {T.PHASE_NAMES[phase] if phase >= 0 else '-':8s} h {v[TUG_H]:6.1f} m "
                  f"at {east:7.0f} E {north:7.0f} N | glider agl {v[AGL]:6.1f} | frame {period_ms:5.1f} ms "
                  f"(plugin {v[FRAME_US]:5.0f} us, tow {v[TOW_US]:4.0f} us) | rope hangs {v[SAG]:4.2f} m over {v[SPAN]:5.1f}",
                  flush=True)
        if now > args.seconds or (now > 5.0 and phase < 0) or not v[TOWING] and now > 10.0:
            break
        if sweep.best >= args.turn:
            print(f"{now:5.1f}s the tug has gone {sweep.best:.0f} degrees round its thermal", flush=True)
            break
    stream.close()
    api.command("sim/flight_controls/glider_tow_release")
    straight = math.radians(runway)
    off_line = max(abs(r[3] * math.cos(straight) - r[4] * math.sin(straight)) for r in rows)
    top = max(r[2] for r in rows)
    later = len(set(sweep.places) - sweep.first)
    where = ("" if sweep.which is None else
             f" (now {math.hypot(*sweep.where(sweep.which, time.monotonic())) / 1000:.1f} km from the tug's start, "
             f"{'a cloud spot' if sweep.which in spot_keys else 'not a cloud spot'}'s, "
             f"{'known before the tow' if sweep.which in sweep.first else 'born after the first ask'})")
    print(f"the tug climbed to {top:.0f} m, strayed at most {off_line:.0f} m from the runway's line, took "
          f"{len(sweep.targets)} thermal(s), and went {sweep.best:.0f} degrees round the one it flew to{where}; "
          f"{len(sweep.places)} thermals seen, {later} after the first ask", flush=True)
    print(f"worst frame {worst_ms:.1f} ms (60 fps is 16.7)", flush=True)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "phase", "tug_h", "tug_e", "tug_n", "agl", "frame_ms", "plugin_us", "tow_us", "sag_m", "span_m"])
        w.writerows(rows)
    ok, why = verdict(flew, sweep, args.turn, spot_keys)
    print(("PASS: the tug circles the thermal it flies to" if ok else f"FAIL: the tug {why}"), flush=True)
    release(api)
    put_back()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
