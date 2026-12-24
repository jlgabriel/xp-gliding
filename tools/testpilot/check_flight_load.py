"""A prepared flight started from inside X-Plane by a plugin, flown a little, and started again.

Usage (X-Plane running, with XP-Gliding and tools/flightprobe/PI_xpg_flightprobe.py installed):
    python tools/testpilot/check_flight_load.py

1. Another flight first, as a pilot would have: a Cessna 172 on a runway at Hobbs.
2. `first`: Tobalaba, runway 01, the ASK 21 behind the tug, 13:00 with 8 kt from 350, a seed, tow
   route and release height that are not the pilot's. Thermals written at 13:00:30 and 13:01:00.
3. A short tow, so there is a flight to leave behind.
4. `repeat`: the same request, with the ASK 21 already loaded and in the air.
5. The HUD off and on by its command, which saves the settings: the pilot's must be as they were.
6. `missing`: the same with an aircraft that is not there. The flight must go on as it was.

Then `compare` prints what was asked against what was seen, and the two skies against each other.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from airstart import ASK21, DAY_OF_YEAR, KHOB, PAYLOAD_KG, calm_clear_weather, weather  # noqa: E402
from probe_tow import SCTB, TUG, screenshot  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
FOLDER = os.path.join(XPLANE, "Output", "xpg-flightprobe")
EVENTS = os.path.join(FOLDER, "events.jsonl")
HOUR, WIND_KT, WIND_FROM = 13.0, 8.0, 350.0
MARKS = (30, 60)
PAUSED = "sim/time/paused"


def tobalaba(aircraft=ASK21):
    lat, lon, elev = SCTB
    wind = ((2000.0, WIND_KT, WIND_FROM, 0.0), (18000.0, WIND_KT, WIND_FROM, 0.0))
    return {
        "aircraft": {"path": aircraft},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
        "runway_start": {"airport_id": "SCTB", "runway": "01", "tow_type": "tug", "tow_aircraft": {"path": TUG}},
        "local_time": {"day_of_year": DAY_OF_YEAR, "time_in_24_hours": HOUR},
        "weather": weather(lat, lon, elev, wind=wind),
    }


def request(label, init):
    with open(os.path.join(FOLDER, "request.json"), "w", encoding="utf-8") as f:
        json.dump({"label": label, "init": init, "hour": HOUR, "marks_s": MARKS,
                   "datarefs": {"xp_gliding/seed": 7, "xp_gliding/tow/route_choice": 1,
                                "xp_gliding/tow_release_m": 400.0}}, f)


def events():
    try:
        with open(EVENTS, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.endswith("\n")]
    except OSError:
        return []


def wait_loaded(api, seconds=300.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(1.0)
        try:
            return api.get(PAUSED)
        except (RuntimeError, KeyError, OSError):
            continue
    raise TimeoutError("no flight loaded")


def unpause(api):
    """12.4.4: a flight started through the API can leave the main menu up, which pauses the sim."""
    if api.get(PAUSED):
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)
        return True
    return False


def run(api, label, init):
    request(label, init)
    api.command("xpg_flightprobe/start")
    print(f"{label}: asked", flush=True)
    end, said = time.monotonic() + 420.0, False
    while time.monotonic() < end:
        time.sleep(1.0)
        mine = [e for e in events() if e["label"] == label]
        kinds = [e["kind"] for e in mine]
        if "initFlight failed" in kinds:
            time.sleep(8.0)
            print(f"{label}: refused: {mine[kinds.index('initFlight failed')]}", flush=True)
            return
        if "initFlight" in kinds and not said:
            said = True
            print(f"{label}: {mine[kinds.index('initFlight')]}", flush=True)
        last = [e for e in mine if e["kind"] == "sample"][-6:]
        if said and len(last) == 6 and all(e.get("paused") for e in last):
            print(f"{label}: paused after loading; menu toggled", flush=True)
            unpause(api)
            time.sleep(3.0)
        if kinds.count("mark") == len(MARKS):
            print(f"{label}: both marks reached", flush=True)
            return
    raise TimeoutError(f"{label}: not finished")


def main():
    os.makedirs(FOLDER, exist_ok=True)
    for name in os.listdir(FOLDER):
        if name == "events.jsonl" or name.startswith("thermals-"):
            os.remove(os.path.join(FOLDER, name))
    api = XPlaneWebAPI(timeout=60.0)
    print("another flight first: a Cessna at Hobbs", flush=True)
    api.start_flight({
        "aircraft": {"path": "Aircraft/Laminar Research/Cessna 172 SP/Cessna_172SP.acf"},
        "runway_start": {"airport_id": "KHOB", "runway": "03"},
        "local_time": {"day_of_year": 100, "time_in_24_hours": 9.0},
        "weather": calm_clear_weather(*KHOB),
    })
    time.sleep(5.0)
    wait_loaded(api)
    time.sleep(10.0)
    print("menu toggled" if unpause(api) else "not paused", flush=True)
    time.sleep(5.0)

    run(api, "first", tobalaba())
    screenshot(api, "first, a minute after 13:00")
    subprocess.run([sys.executable, os.path.join(HERE, "probe_tow.py"), "--no-start", "--seconds", "60",
                    "--release-agl", "150", "--after-s", "3", "--out", os.path.join(FOLDER, "tow.csv")], timeout=240)
    run(api, "repeat", tobalaba())
    screenshot(api, "repeat, a minute after 13:00")
    settings_kept(api)
    run(api, "missing", tobalaba("Aircraft/Not There/none.acf"))
    compare()


def settings_kept(api):
    """The HUD's command saves the settings: the pilot's, not the ones this test put in use."""
    path = os.path.join(XPLANE, "Output", "xp-gliding", "config.json")
    with open(path, encoding="utf-8") as f:
        before = json.load(f)
    stamp = os.path.getmtime(path)
    for _ in range(2):
        api.command("xp_gliding/hud/toggle")
        time.sleep(1.0)
    with open(path, encoding="utf-8") as f:
        after = json.load(f)
    ok = after == before and os.path.getmtime(path) > stamp and api.get("xp_gliding/seed") == 7
    print(f"the pilot's settings after a save in the prepared flight: {'PASS' if ok else 'FAIL'} "
          f"{ {k: (before.get(k), v) for k, v in after.items() if before.get(k) != v} }", flush=True)


def metres(a, b):
    n = math.radians(a["lat"] - b["lat"]) * 6371000.0
    e = math.radians(a["lon"] - b["lon"]) * 6371000.0 * math.cos(math.radians(a["lat"]))
    return math.hypot(e, n)


def compare():
    seen = events()
    for label in ("first", "repeat", "missing"):
        mine = [e for e in seen if e["label"] == label]
        t0 = next((e["wall"] for e in mine if e["kind"] == "before"), 0.0)
        print(f"--- {label}")
        for e in mine:
            if e["kind"] != "sample":
                rest = {k: v for k, v in e.items() if k not in ("wall", "label", "kind")}
                print(f"{e['wall'] - t0:8.2f}s {e['kind']}: {rest}")
        for e in [e for e in mine if e["kind"] == "sample"][:4]:
            print(f"{e['wall'] - t0:8.2f}s sample: { {k: v for k, v in e.items() if k not in ('label', 'kind', 'wall')} }")
    for mark in MARKS:
        try:
            skies = []
            for label in ("first", "repeat"):
                with open(os.path.join(FOLDER, f"thermals-{label}-{mark}.json"), encoding="utf-8") as f:
                    skies.append(json.load(f))
        except OSError as exc:
            print(f"mark {mark}: {exc}")
            continue
        a, b = ({str(t["key"]): t for t in sky["thermals"]} for sky in skies)
        both = a.keys() & b.keys()
        print(f"--- skies at {mark} s: {len(a)} and {len(b)} thermals, {len(both)} the same; "
              f"sky clock {skies[0]['sky_t_s']:.1f} and {skies[1]['sky_t_s']:.1f}")
        if both:
            print(f"    apart: {max(metres(a[k], b[k]) for k in both):.1f} m at most; "
                  f"core {max(abs(a[k]['core_ms'] - b[k]['core_ms']) for k in both):.3f} m/s at most; "
                  f"age {max(abs(a[k]['birth_s'] - b[k]['birth_s']) for k in both):.2f} s at most")


if __name__ == "__main__":
    compare() if sys.argv[1:] == ["compare"] else main()
