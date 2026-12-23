"""Set up a hand flight toward a slope in the sun (engine/slopes.py) in X-Plane, paused and ready.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/slope_flight.py [--aircraft ng|ask21] [--seed 82]

Replaces the current flight with an air start over the hills east of Santiago on 22 December at 11:00, a
blue day with zi 3000 m (some 1400 m deep at that hour), 4 kt from the west, sunny slopes on. The test
pilot flies the first RUN_UP_S, westwards, and the sim is paused about 2 km from the east face of a crest
2590 m high, which runs north to south across the way, over a valley at 1600 m.

The seed is a good one, chosen offline among 200: two thermals of the face ahead, 1.9 and 2.2 km away, that
live 10 and 12 minutes more. One in five has one as strong there, so many days show less.

The plugin's settings stay as the flight needs them (SETTINGS): slopes on, HUD on, markers off. The
ones they had are printed.

Setup tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_slopes as cs  # noqa: E402
from airstart import ASK21, PAYLOAD_KG, air_start, set_airspeed, weather  # noqa: E402
from control import Gains  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.engine import field as fld  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G, P = cs.G, "sim/flightmodel/position/"
# The sky's level goes with the ground it begins over: here 1950 m, so the thermals end at some 3350.
START = (-33.42, -70.381)
START_MSL_M, HEADING, KMH, KT, HOUR = 2780.0, 270.0, 100.0, 4.0, 11.0
RUN_UP_S = 40.0
AIRCRAFT = {"ng": ("Aircraft/Extra Aircraft/ASG29_B21_NG/ASG29_B21_NG.acf", [90.0] + [0] * 8,
                   Gains(roll_limit=1.0, kphi=0.04, kp=0.03)),
            "ask21": (ASK21, PAYLOAD_KG, None)}
SETTINGS = {**cs.SETTINGS, "enabled": 1, "slopes_enabled": 1, "hud_enabled": 1, "edge_enabled": 0, "lean_enabled": 0,
            "wind_at_clouds": 0, "xpsky_level": 0, "sky_index": fld.SKY_NAMES.index("wide_carriers")}


class Course:
    """Hold a track."""

    def __init__(self, course):
        self.course = course

    def bank(self, track_deg, east_m, north_m):
        return max(-20.0, min(20.0, 1.0 * ((self.course - track_deg + 180.0) % 360.0 - 180.0)))


def set_up(api, aircraft="ng", seed=82, run_up_s=RUN_UP_S):
    path, payload, gains = AIRCRAFT[aircraft]
    settings = {**SETTINGS, "seed": seed}
    try:  # before the flight, so that its sky begins as it is to be; after the first one of X-Plane they are not there
        before = {k: api.get(G + k) for k in settings}
        for k, value in settings.items():
            api.set(G + k, value)
    except (KeyError, RuntimeError):
        before = None
    wind = [(ft, KT, 270.0, 0.0) for ft in (3000, 6000, 9000, 12000, 16000)]
    air_start(api, START_MSL_M, KMH, HEADING, *START, weather(*START, 1950.0, wind=wind), hour=HOUR,
              day_of_year=cs.DAY_OF_YEAR, settle_s=0.0, aircraft=path, payload_kg=payload)
    api.command("sim/operation/pause_on")
    if before is None:
        before = {k: api.get(G + k) for k in settings}
        for k, value in settings.items():
            api.set(G + k, value)
    changed = {k: v for k, v in before.items() if abs(v - settings[k]) > 1e-6}
    print("settings as they were, of those changed:", changed or "none changed", flush=True)
    time.sleep(12.0)  # scenery and plugins finish loading
    set_airspeed(api, KMH / 3.6, HEADING)
    api.command("sim/operation/pause_off")
    time.sleep(1.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
    try:
        reason, _ = Pilot(api, LocalFrame(*START)).run(KMH, run_up_s, Course(HEADING), settle_s=0.0, min_agl=200.0,
                                                       gains=gains, quiet=True)
    finally:
        api.command("sim/operation/pause_on")
    time.sleep(0.5)
    v = {k: api.get(k) for k in (P + "latitude", P + "longitude", P + "elevation", P + "y_agl", P + "true_psi",
                                 P + "indicated_airspeed", "sim/time/local_time_sec", G + "slopes/active", G + "slopes/alive",
                                 G + "slopes/ground_missed", G + "day/zi_now_m", G + "day/wstar_ms", "sim/time/paused",
                                 "sim/cockpit2/controls/gear_handle_down", "sim/cockpit2/controls/flap_handle_request_ratio",
                                 "sim/cockpit2/controls/speedbrake_ratio", "sim/flightmodel/weight/m_total")}
    print(f"run-up ended by {reason}; at {v[P + 'latitude']:.4f} {v[P + 'longitude']:.4f}, {v[P + 'elevation']:.0f} m MSL, "
          f"{v[P + 'y_agl']:.0f} m AGL, heading {v[P + 'true_psi']:.0f}, {v[P + 'indicated_airspeed']:.0f} kt")
    for k, value in list(v.items())[6:]:
        print(f"  {k} {value:.6g}")
    print("Press P to fly.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--aircraft", choices=sorted(AIRCRAFT), default="ng")
    parser.add_argument("--seed", type=int, default=82)
    args = parser.parse_args()
    set_up(XPlaneWebAPI(timeout=240.0), args.aircraft, args.seed)


if __name__ == "__main__":
    main()
