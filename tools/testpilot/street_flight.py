"""Set up a hand flight along a thermal street in X-Plane, paused and ready.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/street_flight.py           # set it up
    python tools/testpilot/street_flight.py --plan    # no simulator: the streets around, by the engine

Replaces the current flight with an air start of the ASK 21 over the plain at Hobbs at 14:00, in the
sky of check_streets.py: 20 kt from the west at every height, w* 3 m/s, zi 2000 m, seed 1. The test
pilot flies the first RUN_UP_S, northwards, while the clouds fill in, and the sim is paused some 2 km
south of a street that runs east for 16 km and more without a gap. The next one is 5.6 km further north, and
begins about where the pilot is after some 6 km along the first.

The plugin's settings stay as the flight needs them (SETTINGS): streets on, HUD on, markers off. The
ones they had are printed.

Setup tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_streets as cs  # noqa: E402
from airstart import KHOB, air_start, weather  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402

G, P = cs.G, cs.P
EAST, SOUTH_OF_IT = -6000.0, 2000.0  # where the pilot takes over, m: east of Hobbs, and from the street
RUN_UP_S = 165.0
START_AGL = 1400.0  # the run-up costs some 150 m
SETTINGS = {"enabled": 1, "thermals_enabled": 1, "clouds_enabled": 1, "wind_enabled": 1, "areas_enabled": 0,
            "sun_enabled": 1, "weather_base_enabled": 0, "wstar_ms": cs.WSTAR, "zi_m": cs.ZI, "seed": cs.SEED,
            "sky_index": cs.SETTINGS["sky_index"], "markers_enabled": 0, "hud_enabled": 1, "streets_enabled": 1}


def plan():
    """(lat, lon) of the start, and the street's own place where the pilot joins it, in the sky."""
    field = cs.engine_sky(True, KHOB[0], KHOB[1], cs.T0, 16000.0)
    streets = field.streets
    line0 = math.floor(streets._chart(streets.plans[0], *KHOB[:2])[1] / streets.plans[0].spacing_m)
    wstar = cs.WSTAR * field.cycle.strength_share(*KHOB[:2], cs.T0)
    found = []
    for line in range(line0 - 2, line0 + 4):
        es = [EAST + 1000.0 * i for i in range(17)]
        ns = [cs.street_n(field, line, e) for e in es]
        here = [streets._strength(line, streets._chart(streets.plans[0], *field.frame.to_latlon(e, n))[0])
                for e, n in zip(es, ns)]
        # Joined two minutes after the pilot takes over, flown eastwards.
        lift = [field.lift_at(e, n, 1200.0, cs.T0 + RUN_UP_S + 120.0 + (e - EAST) / cs.TAS, wstar, cs.ZI)
                for e, n in zip(es, ns)]
        found.append((line, ns[0], min(here)))
        print(f"street {line}: {ns[0] / 1000:+.1f} km north of Hobbs, strength "
              f"{min(here):.1f} to {max(here):.1f} over 16 km, lift every km "
              + " ".join(f"{w:+.1f}" for w in lift))
    south = [f for f in found if f[1] < 0.0 and f[2] > 0.95]
    _, n, _ = max(south, key=lambda f: f[1])
    start = field.frame.to_latlon(EAST, n - SOUTH_OF_IT - cs.TAS * RUN_UP_S)
    print(f"the flight's: {n / 1000:+.1f} km; start {start[0]:.4f}, {start[1]:.4f}, course 0")
    return start


def set_up(start):
    from pilot import Pilot
    from xpweb import XPlaneStream, XPlaneWebAPI

    api = XPlaneWebAPI(timeout=60.0)
    lat, lon = start
    try:  # a new flight in the same aircraft keeps the sky's offset of the one before: start there
        lat, lon = lat + api.get(G + "wind/dlat_deg"), lon + api.get(G + "wind/dlon_deg")
    except (KeyError, RuntimeError):
        pass  # no flight yet: no offset
    wind = [(ft, cs.KT, 270.0, 0.0) for ft in (3000, 6000, 9000, 12000, 16000)]
    air_start(api, KHOB[2] + START_AGL, cs.TAS * 3.6, 0.0, lat, lon, weather(lat, lon, KHOB[2], wind=wind),
              hour=cs.HOUR, settle_s=0.0)
    api.command("sim/operation/pause_on")
    before = {k: api.get(G + k) for k in SETTINGS}
    changed = {k: v for k, v in before.items() if abs(v - SETTINGS[k]) > 1e-6}
    print("settings as they were, of those changed:", changed or "none changed", flush=True)
    for k, value in SETTINGS.items():
        api.set(G + k, value)
    time.sleep(12.0)  # scenery and plugins finish loading
    api.set(P + "local_vx", cs.KT * cs.sr.KT_MS)
    api.set(P + "local_vy", 0.0)
    api.set(P + "local_vz", -cs.TAS)
    api.command("sim/operation/pause_off")
    time.sleep(1.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
    stream = XPlaneStream(api, cs.WATCH)
    try:
        stream.wait_for(cs.WATCH)
        first = stream.snapshot()[0]
        lat_k, lon_k = P + "latitude", P + "longitude"
        frame = LocalFrame(first[lat_k] - first[G + "wind/dlat_deg"], first[lon_k] - first[G + "wind/dlon_deg"])
        line = cs.AirLine(frame, 0.0)

        def on_step(v, pilot):
            r = stream.snapshot()[0]
            line.e, line.n = frame.to_enu(r[lat_k] - r[G + "wind/dlat_deg"], r[lon_k] - r[G + "wind/dlon_deg"])
            line.heading = r[P + "true_psi"]

        reason, _ = Pilot(api, LocalFrame(lat, lon)).run(cs.KMH, RUN_UP_S, line, settle_s=0.0, min_agl=200.0,
                                                         on_step=on_step, quiet=True)
    finally:
        api.command("sim/operation/pause_on")
        stream.close()
    time.sleep(0.5)
    v = {k: api.get(k) for k in (P + "latitude", P + "longitude", P + "elevation", P + "y_agl", P + "true_psi",
                                 G + "streets/strength", G + "streets/axis_deg", G + "streets/spacing_m")}
    print(f"run-up ended by {reason}; paused at {v[P + 'latitude']:.4f} {v[P + 'longitude']:.4f}, "
          f"{v[P + 'elevation']:.0f} m MSL, {v[P + 'y_agl']:.0f} m AGL, heading {v[P + 'true_psi']:.0f}; streets: "
          f"strength {v[G + 'streets/strength']:.2f}, toward {v[G + 'streets/axis_deg']:.0f}, "
          f"{v[G + 'streets/spacing_m']:.0f} m apart. Press P to fly.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--plan", action="store_true", help="only print the streets and the start")
    args = parser.parse_args()
    start = plan()
    if not args.plan:
        set_up(start)


if __name__ == "__main__":
    main()
