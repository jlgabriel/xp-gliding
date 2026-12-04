"""Check our tug pilot and winch driver in X-Plane (the plugin installed, X-Plane running).

`tug`: picks a route and release height through the plugin's datarefs, starts the ASK 21 on
runway 01 at Tobalaba behind X-Plane's tug, releases the brake and follows the tug with a simple
law, releases the rope a few seconds after the tug reaches the release height, then glides
straight ahead while the tug's phases are watched until it has landed and parked.

`winch`: starts a winch launch there, sees the winch held until the brake is released, flies the
launch with a simple law (rotation once flying, a climb attitude eased when slow, wings level)
and watches the driver's phase, power, the cable's pull and angle until the launch ends and
X-Plane's own winch values come back.

Prints a line a second and writes a CSV to --out. Test tool, not part of the plugin.
License: GPL-3.0-or-later.
"""

import argparse
import atexit
import csv
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from pilot import AGL, IAS, KT_TO_KMH, OVERRIDES, P, PHI, Q, THETA, YOKE, release  # noqa: E402
from probe_tug_winch import (BETA, GX, GY, GZ, LINE_A, LINE_F, LINE_P, PSI, TOWING, TX, TY, TZ,  # noqa: E402
                             clamp, start, wrap180)
from xpweb import XPlaneStream, XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.tug import ROUTE_CHOICES  # noqa: E402
from xp_gliding.engine import tug as T  # noqa: E402
from xp_gliding.engine import winch as W  # noqa: E402

ROUTE = "xp_gliding/tow/route_choice"
RELEASE_M = "xp_gliding/tow_release_m"
TUG_PHASE, TUG_ROUTE, TUG_H, TUG_V = ("xp_gliding/tug/" + n for n in ("phase", "route", "height_m", "speed_kmh"))
W_PHASE, W_BHP, W_KT, W_F, W_ANG = ("xp_gliding/winch/" + n for n in ("phase", "bhp", "speed_kt", "force_n",
                                                                    "angle_deg"))
XP_WINCH = ("sim/world/winch/winch_speed_knots", "sim/world/winch/winch_max_bhp",
            "sim/world/winch/winch_ramp_up_time_sec")
VS = "sim/aircraft/view/acf_Vs"
BASE = (IAS, THETA, PHI, PSI, Q, P, BETA, AGL, GX, GY, GZ, LINE_A, LINE_P, LINE_F, TOWING)


def fly(v, heading, theta_cmd):
    """Wings level on heading (banking to it once flying), pitch to theta_cmd (None: stick free)."""
    err = wrap180(heading - v[PSI])
    flying = v[AGL] > 1.5
    phi_cmd = clamp(1.0 * err, 20.0) if flying else 0.0
    roll = clamp(0.03 * (phi_cmd - v[PHI]) - 0.01 * v[P], 0.7)
    rudder = clamp(0.03 * err + 0.02 * v[BETA], 0.6)
    pitch = 0.0 if theta_cmd is None else clamp(0.08 * (theta_cmd - v[THETA]) - 0.03 * v[Q], 0.7)
    return {YOKE[0]: pitch, YOKE[1]: roll, YOKE[2]: rudder}


def force_of(v):
    return math.sqrt(sum(f * f for f in v[LINE_F]))


def run_tug(api, args):
    names = BASE + (TX, TY, TZ, TUG_PHASE, TUG_ROUTE, TUG_H, TUG_V)
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    time.sleep(1.0)
    v, _ = stream.snapshot()
    print(f"loaded: tug phase {v[TUG_PHASE]} route {v[TUG_ROUTE]} "
          f"({ROUTE_CHOICES[int(v[TUG_ROUTE])] if v[TUG_ROUTE] >= 0 else 'X-Plane'}), "
          f"acf_Vs {api.get(VS):.1f}", flush=True)
    runway = v[PSI]
    atexit.register(release, api)
    stream.set_many({name: 1 for name in OVERRIDES})
    time.sleep(2.0)
    api.command("sim/flight_controls/park_brake_release")
    rows, next_print, t_start = [], 0.0, time.monotonic()
    t_top = t_off = None
    airborne = False
    phases_seen = []
    while True:
        time.sleep(0.02)
        now = time.monotonic() - t_start
        v, _ = stream.snapshot()
        ias = v[IAS] * KT_TO_KMH
        phase = int(v[TUG_PHASE])
        if not phases_seen or phases_seen[-1] != phase:
            phases_seen.append(phase)
            print(f"{now:5.1f}s tug phase -> {T.PHASE_NAMES[phase] if phase >= 0 else 'X-Planes'}", flush=True)
        airborne = airborne or v[AGL] > 1.0
        if t_off is None:
            # On tow: towards the tug, a little above it.
            bearing = math.degrees(math.atan2(v[TX] - v[GX], -(v[TZ] - v[GZ])))
            heading = bearing if airborne else runway
            if not airborne:
                theta = None if ias < 70.0 else 10.0
            else:
                theta = clamp(3.0 + 0.4 * (v[TY] + 2.0 - v[GY]), 12.0)
        else:
            heading, theta = runway, (0.0 if v[AGL] > 8.0 else 2.0)
        stream.set_many(fly(v, heading, theta))
        if t_top is None and v[TUG_H] >= args.release_m - 3.0:
            t_top = now
        if t_off is None and t_top is not None and now - t_top > args.hold_s:
            api.command("sim/flight_controls/glider_tow_release")
            t_off = now
            print(f"{now:5.1f}s glider released at {v[AGL]:.0f} m", flush=True)
        rows.append([round(now, 2), phase, round(v[TUG_H], 1), round(v[TUG_V], 1), round(v[AGL], 1),
                     round(ias, 1), round(force_of(v)), int(v[TOWING]), round(v[TX], 1), round(v[TY], 1),
                     round(v[TZ], 1)])
        if now >= next_print:
            next_print += 1.0
            print(f"{now:5.1f}s tug {T.PHASE_NAMES[phase] if phase >= 0 else '-':8s} h {v[TUG_H]:6.1f} m "
                  f"{v[TUG_V]:5.1f} km/h | glider agl {v[AGL]:6.1f} ias {ias:5.1f} | rope {force_of(v):6.0f} N "
                  f"towing {int(v[TOWING])}", flush=True)
        if phase == T.PARKED or now > args.seconds or (now > 5.0 and phase < 0):
            break
    stream.close()
    print("phases: " + " > ".join(T.PHASE_NAMES[p] if p >= 0 else "X-Plane's" for p in phases_seen), flush=True)
    return ["t", "phase", "tug_h", "tug_kmh", "agl", "ias", "rope_n", "towing", "tx", "ty", "tz"], rows


def run_winch(api, args):
    names = BASE + (W_PHASE, W_BHP, W_KT, W_F, W_ANG) + XP_WINCH
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    time.sleep(1.0)
    v, _ = stream.snapshot()
    print(f"loaded: winch phase {v[W_PHASE]}, X-Plane's winch now "
          + ", ".join(f"{n.split('/')[-1]} {v[n]:.1f}" for n in XP_WINCH) + f"; acf_Vs {api.get(VS):.1f}",
          flush=True)
    runway = v[PSI]
    gx0, gz0 = v[GX], v[GZ]
    atexit.register(release, api)
    stream.set_many({name: 1 for name in OVERRIDES})
    for _ in range(100):  # held while the brake is on
        time.sleep(0.02)
        v, _ = stream.snapshot()
        stream.set_many(fly(v, runway, None))
    print(f"brake on for 2 s: winch phase {v[W_PHASE]}, speed {v[XP_WINCH[0]]:.1f} kt, "
          f"power {v[XP_WINCH[1]]:.1f} bhp, glider moved {math.hypot(v[GX] - gx0, v[GZ] - gz0):.1f} m", flush=True)
    api.command("sim/flight_controls/park_brake_release")
    rows, next_print, t_start = [], 0.0, time.monotonic()
    airborne, up_t, t_done = False, None, None
    pilot_released = False
    while True:
        time.sleep(0.02)
        now = time.monotonic() - t_start
        v, _ = stream.snapshot()
        ias = v[IAS] * KT_TO_KMH
        if not airborne and v[AGL] > 0.5:
            airborne, up_t = True, now
        if not airborne:
            theta = None if ias < 75.0 else 8.0
        elif t_done is None:
            theta = min(30.0, 8.0 + 4.0 * (now - up_t)) - max(0.0, 1.5 * (90.0 - ias))
        else:
            theta = -2.0 if v[AGL] > 10 else 2.0
        stream.set_many(fly(v, runway, theta))
        phase = int(v[W_PHASE])
        if phase == W.DONE and t_done is None:
            t_done = now
            print(f"{now:5.1f}s launch over at {v[AGL]:.0f} m", flush=True)
        if not pilot_released and airborne and v[W_ANG] >= args.release_angle and t_done is None:
            api.command("sim/flight_controls/winch_release")
            pilot_released = True
            print(f"{now:5.1f}s pilot released at {v[W_ANG]:.0f} degrees, {v[AGL]:.0f} m", flush=True)
        rows.append([round(now, 2), phase, round(v[AGL], 1), round(ias, 1), round(v[THETA], 1),
                     round(v[W_F]), round(v[W_ANG], 1), round(v[W_BHP], 1), round(v[W_KT], 1),
                     round(v[XP_WINCH[0]], 1), round(v[XP_WINCH[1]], 1)])
        if now >= next_print:
            next_print += 1.0
            print(f"{now:5.1f}s {W.PHASE_NAMES[phase] if phase >= 0 else '-':6s} agl {v[AGL]:6.1f} ias {ias:5.1f} "
                  f"th {v[THETA]:+5.1f} | cable {v[W_F]:6.0f} N at {v[W_ANG]:4.1f} deg | driver "
                  f"{v[W_BHP]:5.1f} bhp {v[W_KT]:4.1f} kt | X-Plane's {v[XP_WINCH[1]]:5.1f} bhp "
                  f"{v[XP_WINCH[0]]:4.1f} kt", flush=True)
        if (t_done is not None and now - t_done > 7.0) or now > args.seconds:
            break
    v, _ = stream.snapshot()
    print(f"after: winch phase {v[W_PHASE]}, X-Plane's winch "
          + ", ".join(f"{n.split('/')[-1]} {v[n]:.1f}" for n in XP_WINCH), flush=True)
    if t_done is None:
        api.command("sim/flight_controls/winch_release")
    stream.close()
    return ["t", "phase", "agl", "ias", "theta", "force_n", "angle", "bhp", "speed_kt", "xp_kt", "xp_bhp"], rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("tug", "winch"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--seconds", type=float, default=180.0)
    parser.add_argument("--route", default="left_circuit", choices=ROUTE_CHOICES)
    parser.add_argument("--release-m", type=float, default=200.0)
    parser.add_argument("--hold-s", type=float, default=3.0, help="tug: release this long after the height")
    parser.add_argument("--release-angle", type=float, default=70.0, help="winch: the pilot releases here")
    args = parser.parse_args(argv)
    api = XPlaneWebAPI(timeout=30.0)
    start(api, "tug" if args.what == "tug" else "winch")
    if args.what == "tug":  # chosen with the tug waiting on the runway, as a pilot does from the menu
        api.set(ROUTE, ROUTE_CHOICES.index(args.route))
        api.set(RELEASE_M, args.release_m)
        time.sleep(1.0)
    try:
        header, rows = (run_tug if args.what == "tug" else run_winch)(api, args)
    finally:
        release(api)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{len(rows)} rows -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
