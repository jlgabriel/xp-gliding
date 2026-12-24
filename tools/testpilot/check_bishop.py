"""Bishop's wave loaded from inside X-Plane: on the ground first, then in the air; and there and back.

Usage (X-Plane running with a flight loaded, XP-Gliding and tools/flightprobe/PI_xpg_flightprobe.py
installed). Each part is a run of its own, a minute or so; with none, all in this order:
    python tools/testpilot/check_bishop.py [home] [raw] [direct] [ground] [repeat] [band] [back]
    python tools/testpilot/check_bishop.py compare

home    Tobalaba as in check_flight_load.py, thermals written at 13:00:30 and 13:01:00.
raw     Bishop: the ASK 21 on runway 26 at KBIH; when the flight reads as asked, put in the air
        upwind of the first band (docs/wave-tutorial.md), X-Plane's first seconds left as they are.
direct  The same place as an air start of X-Plane's own, without the ground first. The glider is
        held in steady flight at 85 km/h until the wind, the airspeed and the wave are there, then
        let go, trimmed.
ground  The ground first, as in raw, and held and let go as in direct.
repeat  ground again, from the air at Bishop.
band    The test pilot flies on, downwind into the band.
back    Tobalaba again. Its thermals against those of home.

Astra's four checks (2026-12-23): ready by what is seen, a settled glider, when the lift and when
the lenticular appear, and the same sky after a flight somewhere else.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import csv
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from airstart import ASK21, PAYLOAD_KG, weather  # noqa: E402
from check_flight_load import EVENTS, FOLDER, HOUR, MARKS, events, metres, tobalaba, unpause  # noqa: E402
from pilot import OVERRIDES, YOKE, Pilot  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
LAT, LON, MSL, HEADING, IAS_KMH = 37.28, -118.64, 4100.0, 70.0, 85.0
DAY, WIND_KT, WIND_FROM = 345, 30.0, 250.0  # 12 December
FIELD_M = 1257.0
RECORD_S = 20.0
THETA, SINK_MS, TRIM = 5.4, 1.0, 0.7  # held at 85 km/h by the test pilot here, 2026-12-24
# Every setting of ours that the day depends on: the flight before may have left another.
WAVE_DAY = {"seed": 7, "wave_ms": 3.0, "wave_terrain": 1, "wave_weather": 0, "wave_lens": 1,
            "thermals_enabled": 0, "markers_enabled": 1}
HOME_DAY = {"seed": 7, "tow/route_choice": 1, "tow_release_m": 400.0, "wave_ms": 0.0, "wave_lens": 0,
            "thermals_enabled": 1, "markers_enabled": 1}


def bishop(on_ground=True):
    tas = IAS_KMH / 3.6 / math.sqrt((1.0 - 2.25577e-5 * MSL) ** 4.2559)
    where = ({"runway_start": {"airport_id": "KBIH", "runway": "26"}} if on_ground else
             {"lle_air_start": {"latitude": LAT, "longitude": LON, "elevation_in_meters": MSL,
                                "heading_true": HEADING, "speed_in_meters_per_second": tas}})
    return {
        "aircraft": {"path": ASK21},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
        **where,
        "local_time": {"day_of_year": DAY, "time_in_24_hours": HOUR},
        "weather": weather(LAT, LON, FIELD_M, wind=((5000.0, WIND_KT, WIND_FROM, 0.0),
                                                     (30000.0, WIND_KT, WIND_FROM, 0.0))),
    }


def ask(api, label, init, day, marks=(), ready=None, air=None):
    with open(os.path.join(FOLDER, "request.json"), "w", encoding="utf-8") as f:
        json.dump({"label": label, "init": init, "hour": HOUR, "marks_s": marks, "ready": ready or {}, "air": air,
                   "datarefs": {G + name: value for name, value in day.items()}}, f)
    api.command("xpg_flightprobe/start")
    print(f"{label}: asked", flush=True)


def wait(api, label, kind, count=1, seconds=600.0):
    end, toggled = time.monotonic() + seconds, False
    while time.monotonic() < end:
        time.sleep(0.5)
        mine = [e for e in events() if e["label"] == label]
        found = [e for e in mine if e["kind"] == kind]
        if len(found) >= count:
            print(f"{label}: {kind}", flush=True)
            return found
        bad = [e for e in mine if e["kind"] in ("initFlight failed", "not ready")]
        if bad:
            raise RuntimeError(f"{label}: {bad[-1]}")
        # The main menu left up holds the sim; the probe's own pause lasts 10 s at most.
        last = [e for e in mine if e["kind"] == "sample"][-30:]
        if not toggled and len(last) == 30 and all(e.get("paused") for e in last):
            toggled = unpause(api)
            print(f"{label}: paused after loading; menu toggled", flush=True)
    raise TimeoutError(f"{label}: no {kind}")


def to_bishop(api, label, on_ground, settle, extra=None):
    ready = {"wind_aloft_ms": (WIND_KT * 0.514444, 0.5), "mass": (541.0, 1.0), "seed": (7, 0),
             "hour_s": (3600.0 * HOUR, 60.0), "day": (DAY, 0)}
    ready.update({"lat": (37.372, 0.02), "lon": (-118.365, 0.02)} if on_ground
                 else {"lat": (LAT, 0.02), "lon": (LON, 0.02)})
    air = {"place": on_ground, "lat": LAT, "lon": LON, "msl": MSL, "heading": HEADING, "ias_kmh": IAS_KMH,
           "settle": settle, "theta": THETA, "sink_ms": SINK_MS, "trim": TRIM, "wave": True, "record_s": RECORD_S,
           **(extra or {})}
    stick_centred(api)
    ask(api, label, bishop(on_ground), WAVE_DAY, ready=ready, air=air)
    wait(api, label, "recorded")


def stick_centred(api):
    """With no joystick on, X-Plane keeps the last stick a script wrote: back to the middle."""
    for on in (1, 0):
        for name in OVERRIDES:
            api.set(name, on)
        if on:
            for name in YOKE:
                api.set(name, 0.0)
            time.sleep(0.2)


def into_the_band(api, seconds=70.0):
    """The test pilot flies downwind at 85 km/h from where the recording ended: the wave met on the way."""
    api.set(G + "oxygen_enabled", 1)
    rows, state = [], {"next": 0.0}

    def on_step(v, pilot):
        now = time.monotonic()
        if now < state["next"]:
            return
        state["next"] = now + 2.0
        row = [api.get("sim/flightmodel/position/" + n) for n in ("latitude", "longitude", "elevation", "psi")]
        row += [api.get(G + "wave/w_ms"), api.get(G + "lift_ms"), api.get(G + "hud/te_ms")]
        rows.append(row)
        print("  {:.4f} {:.4f} {:5.0f} m  hdg {:3.0f}  wave {:+.2f}  lift {:+.2f}  TE {:+.2f}".format(*row), flush=True)

    reason, _ = Pilot(api).run(IAS_KMH, seconds, None, settle_s=5.0, min_agl=300.0, on_step=on_step, quiet=True)
    best = max(rows, key=lambda r: r[4])
    print(f"into the band: {reason}; best wave {best[4]:+.2f} m/s at {best[0]:.4f} {best[1]:.4f}", flush=True)


def home(api, label):
    ask(api, label, tobalaba(), HOME_DAY, marks=MARKS)
    wait(api, label, "mark", len(MARKS))


PARTS = {
    "home": lambda api: home(api, "home"),
    "raw": lambda api: to_bishop(api, "raw", True, False),
    "direct": lambda api: to_bishop(api, "direct", False, True),
    "ground": lambda api: to_bishop(api, "ground", True, True),
    "repeat": lambda api: to_bishop(api, "repeat", True, True),
    "band": into_the_band,
    "back": lambda api: home(api, "back"),
}


def forget(label):
    """An earlier run of this part: its events and its files."""
    if os.path.exists(EVENTS):
        kept = [e for e in events() if e["label"] != label]
        with open(EVENTS, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(e) + "\n" for e in kept)
    for name in (f"air-{label}.csv", *(f"thermals-{label}-{mark}.json" for mark in MARKS)):
        path = os.path.join(FOLDER, name)
        if os.path.exists(path):
            os.remove(path)


def main(parts):
    os.makedirs(FOLDER, exist_ok=True)
    api = XPlaneWebAPI(timeout=60.0)
    for part in parts:
        forget(part)
        PARTS[part](api)
        screenshot(api, part)


def compare():
    seen = events()
    for label in dict.fromkeys(e["label"] for e in seen):
        mine = [e for e in seen if e["label"] == label]
        t0 = mine[0]["wall"]
        print(f"--- {label}")
        for e in mine:
            if e["kind"] in ("sample", "message") and e.get("name", "").startswith(("MSG_WILL", "1677")):
                continue
            if e["kind"] in ("before", "after", "sample", "mark"):
                if e["kind"] == "after":
                    keep = ("lat", "lon", "msl", "mass", "wind_x", "wind_z", "hour_s", "paused")
                    print(f"{e['wall'] - t0:8.2f}s after: { {k: e.get(k) for k in keep} }")
                continue
            rest = {k: v for k, v in e.items() if k not in ("wall", "label", "kind")}
            print(f"{e['wall'] - t0:8.2f}s {e['kind']}: {rest}")
        path = os.path.join(FOLDER, f"air-{label}.csv")
        if os.path.exists(path):
            show_air(path)
    same_wave("ground", "repeat")
    same_wave("ground", "direct")
    for mark in MARKS:
        try:
            skies = []
            for label in ("home", "back"):
                with open(os.path.join(FOLDER, f"thermals-{label}-{mark}.json"), encoding="utf-8") as f:
                    skies.append({str(t["key"]): t for t in json.load(f)["thermals"]})
        except OSError as exc:
            print(f"mark {mark}: {exc}")
            continue
        a, b = skies
        both = a.keys() & b.keys()
        far = max((metres(a[k], b[k]) for k in both), default=0.0)
        print(f"--- Tobalaba at {mark} s: {len(a)} and {len(b)} thermals, {len(both)} the same, {far:.1f} m apart at most")


def same_wave(one, other):
    """Two flights' first seconds: how far apart in place, and in the wave met, at the same times."""
    try:
        flights = []
        for label in (one, other):
            with open(os.path.join(FOLDER, f"air-{label}.csv"), encoding="utf-8") as f:
                rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]
            flights.append([dict(r, t=r["t_sim"] - rows[0]["t_sim"]) for r in rows])
    except OSError as exc:
        print(f"{one} and {other}: {exc}")
        return
    a, b = flights
    pairs = [(r, min(b, key=lambda q: abs(q["t"] - r["t"]))) for r in a[::10]]
    print(f"--- {one} and {other}: {max(metres(p, q) for p, q in pairs):.1f} m and "
          f"{max(abs(p['msl'] - q['msl']) for p, q in pairs):.1f} m of height apart at most, wave "
          f"{max(abs(p['wave_w'] - q['wave_w']) for p, q in pairs):.3f} m/s, IAS "
          f"{max(abs(p['ias_kt'] - q['ias_kt']) for p, q in pairs) * 1.852:.1f} km/h")


def show_air(path):
    with open(path, encoding="utf-8") as f:
        rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]
    t0 = rows[0]["t_sim"]
    print("   t s  IAS km/h  theta   phi    psi  alpha   g n    vy    MSL  wind   wave   left stand marks lens")
    due = [0.0, 0.05, 0.1, 0.2, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 35, 39.5]
    for r in rows:
        t = r["t_sim"] - t0
        if due and t >= due[0]:
            while due and t >= due[0]:
                due.pop(0)
            print(f"{t:6.2f}  {r['ias_kt'] * 1.852:7.1f} {r['theta']:+6.1f} {r['phi']:+6.1f} {r['psi']:6.1f} {r['alpha']:+6.1f} "
                  f"{r['g_nrml']:+5.2f} {r['vy']:+6.2f} {r['msl']:6.0f} {math.hypot(r['wind_x'], r['wind_z']):5.1f} "
                  f"{r['wave_w']:+6.2f}  {r['survey_left']:5.0f} {r['wave_active']:3.0f} {r['wave_marks']:5.0f} {r['wave_lenses']:4.0f}")
    speeds = [r["ias_kt"] * 1.852 for r in rows]
    print(f"   IAS {min(speeds):.0f} to {max(speeds):.0f} km/h; g {min(r['g_nrml'] for r in rows):.2f} to "
          f"{max(r['g_nrml'] for r in rows):.2f}; bank at most {max(abs(r['phi']) for r in rows):.1f} deg; "
          f"trim {rows[0]['trim']:.3f} to {rows[-1]['trim']:.3f}")


if __name__ == "__main__":
    if sys.argv[1:] == ["compare"]:
        compare()
    else:
        main(sys.argv[1:] or list(PARTS))
