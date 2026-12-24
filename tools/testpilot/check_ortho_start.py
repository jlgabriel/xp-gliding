"""How soon does streamed photo scenery (OrthoStreamXP) come, in a ground start and in an air start?

Usage (X-Plane running, a flight loaded, with tools/flightprobe/PI_xpg_flightprobe.py):
    python tools/testpilot/check_ortho_start.py ground SCTL 03
    python tools/testpilot/check_ortho_start.py air SCJO 14
    python tools/testpilot/check_ortho_start.py report

The same view is taken in both, paused: 400 m over the field, north, nose 15 deg down. `air` starts
there. `ground` starts on the runway behind the tug, waits a minute as a pilot would, and is then put
there. For a fair pair the two fields must be alike, far apart and new to the photo cache.
`report` counts, for each flight, how OrthoStreamXP served X-Plane's reads, second by second.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import csv
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from airstart import ASK21, DAY_OF_YEAR, PAYLOAD_KG, calm_clear_weather  # noqa: E402
from check_flight_load import EVENTS, FOLDER, XPLANE, events  # noqa: E402
from probe_tow import TUG, screenshot  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

P = "sim/flightmodel/position/"
HEIGHT_M = 400.0
RUNS = os.path.join(FOLDER, "ortho-runs.json")
LOGS = os.path.join(os.environ["LOCALAPPDATA"], "OrthoStreamXP", "logs")


def field(icao):
    """The middle of an airport's first runway and its height (m), from X-Plane's own airports."""
    path = os.path.join(XPLANE, "Global Scenery", "Global Airports", "Earth nav data", "apt.dat")
    height = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            part = line.split()
            if part[:1] == ["1"] and len(part) > 4:
                height = float(part[1]) * 0.3048 if part[4] == icao else None
            elif height is not None and part[:1] == ["100"]:
                return ((float(part[9]) + float(part[18])) / 2.0, (float(part[10]) + float(part[19])) / 2.0, height)
    raise SystemExit(f"{icao} not found")


def note(run):
    runs = json.load(open(RUNS, encoding="utf-8")) if os.path.exists(RUNS) else []
    with open(RUNS, "w", encoding="utf-8") as f:
        json.dump(runs + [run], f, indent=1)


def start(api, kind, icao, runway):
    lat, lon, height = field(icao)
    label = f"ortho-{kind}-{icao}-{int(time.time())}"
    init = {"aircraft": {"path": ASK21},
            "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
            "local_time": {"day_of_year": DAY_OF_YEAR, "time_in_24_hours": 13.0},
            "weather": calm_clear_weather(lat, lon, height)}
    if kind == "air":
        init["lle_air_start"] = {"latitude": lat, "longitude": lon, "elevation_in_meters": height + HEIGHT_M,
                                 "heading_true": 0.0, "speed_in_meters_per_second": 28.0}
    else:
        init["runway_start"] = {"airport_id": icao, "runway": runway, "tow_type": "tug", "tow_aircraft": {"path": TUG}}
    with open(os.path.join(FOLDER, "request.json"), "w", encoding="utf-8") as f:
        json.dump({"label": label, "init": init, "hour": 13.0, "marks_s": [], "datarefs": {}}, f)
    asked = time.time()
    api.command("xpg_flightprobe/start")
    for _ in range(3000):
        time.sleep(0.2)
        done = [e for e in events() if e["label"] == label and e["kind"].startswith("initFlight")]
        if done:
            print(f"{label}: {done[0]}", flush=True)
            return label, asked, time.time(), done[0]["took_s"], height
    raise TimeoutError("not loaded in 600 s")


def look(api, height):
    """Paused, 400 m over the ground here, north and 15 deg down, nothing of the cockpit in sight."""
    api.command("sim/operation/pause_on")
    api.set(P + "local_y", api.get(P + "local_y") + height + HEIGHT_M - api.get(P + "elevation"))
    for name, value in (("psi", 0.0), ("theta", -15.0), ("phi", 0.0)):
        api.set(P + name, value)
    api.command("sim/view/forward_with_nothing")


def main(kind, icao, runway):
    api = XPlaneWebAPI(timeout=60.0)
    label, asked, loaded, took, height = start(api, kind, icao, runway)
    shots = {}
    if kind == "ground":
        shots["runway"] = screenshot(api, "on the runway")
        time.sleep(max(0.0, 60.0 - (time.time() - loaded)))
    look(api, height)
    there = time.time()
    for after in (1, 10, 25, 45):
        time.sleep(max(0.0, after - (time.time() - there)))
        shots[f"{after} s"] = screenshot(api, f"{after} s in the air")
    note({"label": label, "kind": kind, "icao": icao, "asked": asked, "loaded": loaded, "took_s": took,
          "there": there, "shots": shots})
    api.command("sim/operation/pause_off")


def report():
    reads = max(glob.glob(os.path.join(LOGS, "reads-*.csv")), key=os.path.getmtime)
    stamp = os.path.basename(reads)[6:-4]
    zero = time.mktime(time.strptime(stamp, "%Y%m%d-%H%M%S"))
    with open(reads, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["event"] == "read" and r["path"].endswith(".dds") and r["served"]]
    for run in json.load(open(RUNS, encoding="utf-8")):
        print(f"--- {run['label']}: initFlight {run['took_s']:.1f} s")
        spans = [("loading", run["asked"], run["loaded"])]
        spans += [(f"{a}-{b} s after", run["loaded"] + a, run["loaded"] + b)
                  for a, b in ((0, 10), (10, 30), (30, 60), (60, 90), (90, 120))]
        for name, a, b in spans:
            here = [r for r in rows if a <= zero + float(r["time_s"]) < b]
            served, waits = {}, sorted(float(r["wait_ms"] or 0.0) for r in here)
            for r in here:
                key = f"{r['band']}/{r['served']}"
                served[key] = served.get(key, 0) + 1
            print(f"  {name:>14}: {len(here):5d} reads, longest wait {waits[-1] / 1000 if waits else 0:.1f} s, "
                  f"{dict(sorted(served.items()))}")


if __name__ == "__main__":
    report() if sys.argv[1:] == ["report"] else main(*sys.argv[1:])
