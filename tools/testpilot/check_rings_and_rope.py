"""Checks in X-Plane of the markers' ring sizes and of which side the tow rope's slack lies.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_rings_and_rope.py rings
    python tools/testpilot/check_rings_and_rope.py rope

rings: three air starts at the same place and time, so the same sky and the same view, one with
each ring size (`xp_gliding/markers/ring_choice`), with a cockpit screenshot each; then the
three sizes in turn in the last flight. Each time markers must be drawn and the plugin active.

rope: on runway 01 at Tobalaba behind the tug, calm, then with 8 kt from the east and from the
west. `xp_gliding/tow/side_m` is the rope's middle to the right of the line from the glider to
the tug: positive in calm air and with the wind from the west, negative with it from the east.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from airstart import ASK21, PAYLOAD_KG, air_start, weather  # noqa: E402
from probe_tow import SCTB, TUG, screenshot  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
SIZES = ("large", "medium", "small")
PAUSED = "sim/time/paused"


def unpause(api):
    time.sleep(3.0)
    if api.get(PAUSED):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def markers(api):
    return {name: api.get(G + "markers/" + name) for name in ("count", "created", "destroyed", "probe_distance_m")}


def rings(api):
    ok = True
    air_start(api, 1916.0, 95.0, 90.0)  # the plugin's datarefs are there once a flight is loaded
    api.set(G + "markers_enabled", 1)
    for k, size in enumerate(SIZES):
        api.set(G + "markers/ring_choice", k)
        air_start(api, 1916.0, 95.0, 90.0)
        unpause(api)
        api.command("sim/view/3d_cockpit_cmnd_look")
        time.sleep(8.0)
        m, active = markers(api), api.get(G + "active")
        good = m["count"] > 0 and active == 1 and api.get(G + "markers/ring_choice") == k
        ok &= good
        print(f"{size}: {m}, active {active}: {'PASS' if good else 'FAIL'}", flush=True)
        screenshot(api, size)
    for k in (0, 1, 2, 0):
        before = markers(api)
        api.set(G + "markers/ring_choice", k)
        time.sleep(7.0)
        m, active = markers(api), api.get(G + "active")
        good = m["count"] > 0 and active == 1 and m["destroyed"] >= before["destroyed"]
        ok &= good
        print(f"in flight -> {SIZES[k]}: {m}, active {active}: {'PASS' if good else 'FAIL'}", flush=True)
    api.set(G + "markers_enabled", 0)
    return ok


def rope(api):
    lat, lon, elev = SCTB
    ok = True
    for label, wind, sign in (("calm", (), 1.0), ("8 kt from the east", ((3000.0, 8.0, 90.0, 0.0),), -1.0),
                              ("8 kt from the west", ((3000.0, 8.0, 270.0, 0.0),), 1.0)):
        api.start_flight({
            "aircraft": {"path": ASK21},
            "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG), "fueltank_weight_in_kilograms": [0] * 9},
            "runway_start": {"airport_id": "SCTB", "runway": "01", "tow_type": "tug",
                             "tow_aircraft": {"path": TUG}},
            "local_time": {"day_of_year": 305, "time_in_24_hours": 12.0},
            "weather": weather(lat, lon, elev, wind=wind),
        })
        for _ in range(90):
            time.sleep(1.0)
            try:
                api.get(G + "tow/state")
                break
            except (RuntimeError, KeyError, OSError):
                continue
        time.sleep(8.0)
        unpause(api)
        time.sleep(6.0)
        state, side, sag = (api.get(G + "tow/" + n) for n in ("state", "side_m", "sag_m"))
        wx, wz = api.get("sim/weather/aircraft/wind_now_x_msc"), api.get("sim/weather/aircraft/wind_now_z_msc")
        good = state == 1 and side * sign > 0.2
        ok &= good
        print(f"{label}: wind at the glider x {wx:.1f} z {wz:.1f} m/s, rope state {state}, side {side:+.2f} m, "
              f"sag {sag:.2f} m: {'PASS' if good else 'FAIL'}", flush=True)
        api.command("sim/view/3d_cockpit_cmnd_look")
        time.sleep(1.5)
        screenshot(api, label)
    return ok


def main():
    api = XPlaneWebAPI(timeout=30.0)
    ok = {"rings": rings, "rope": rope}[sys.argv[1]](api)
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
