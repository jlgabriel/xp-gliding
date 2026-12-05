"""Two questions before tug routes and the winch are designed (2026-12-03).

`tug`: X-Plane's aerotow with the tug moved by us. Starts the ASK 21 on runway 01 at Tobalaba
behind the PA-18, sets `sim/operation/override/override_planepath[1]` so X-Plane stops moving
AI plane 1, then moves the tug down the runway ourselves (through the web API, ~50 Hz) and
records whether the native line follows the tug and still pulls the glider.

`winch`: X-Plane's own winch launch (`tow_type` "winch"). Records what the line datarefs, the
winch datarefs and the glider do, the glider held by a simple law (wings level, runway heading,
a climb attitude once flying, eased when slow).

Writes a CSV to --out. Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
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

from airstart import ASK21, PAYLOAD_KG, calm_clear_weather  # noqa: E402
from pilot import (AGL, IAS, KT_TO_KMH, OVERRIDES, P, PAUSED, PHI, Q, SIM_TIME, THETA, YOKE,  # noqa: E402
                   release)
from xpweb import XPlaneStream, XPlaneWebAPI  # noqa: E402

SCTB = (-33.4562, -70.5467, 648.0)
TUG = "Aircraft/Laminar Research/Piper PA-18 Super Cub/PA-18-150.acf"
LINE_A = "sim/flightmodel/misc/line_aircraft_xyz"
LINE_P = "sim/flightmodel/misc/line_payload_xyz"
LINE_F = "sim/flightmodel/misc/line_force_xyz"
TOWING = "sim/flightmodel2/misc/tow_in_progress"
PSI = "sim/flightmodel/position/psi"
BETA = "sim/flightmodel/position/beta"
GS = "sim/flightmodel/position/groundspeed"
GX, GY, GZ = ("sim/flightmodel/position/local_" + c for c in "xyz")
TX, TY, TZ = ("sim/multiplayer/position/plane1_" + c for c in "xyz")
TPSI, TTHE, TPHI = ("sim/multiplayer/position/plane1_" + c for c in ("psi", "the", "phi"))
OVERRIDE_PATH = "sim/operation/override/override_planepath"
WINCH = ("sim/world/winch/winch_ramp_up_time_sec", "sim/world/winch/winch_speed_knots",
         "sim/world/winch/winch_initial_length", "sim/world/winch/winch_max_bhp")
BASE = (PAUSED, SIM_TIME, IAS, THETA, PHI, PSI, Q, P, BETA, AGL, GS, GX, GY, GZ,
        LINE_A, LINE_P, LINE_F, TOWING, TX, TY, TZ, TPSI)


def clamp(x, lim):
    return max(-lim, min(lim, x))


def wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


def start(api, tow_type):
    lat, lon, elev = SCTB
    runway = {"airport_id": "SCTB", "runway": "01", "tow_type": tow_type}
    if tow_type == "tug":
        runway["tow_aircraft"] = {"path": TUG}
    api.start_flight({
        "aircraft": {"path": ASK21},
        "weight": {"payload_weight_in_kilograms": list(PAYLOAD_KG),
                   "fueltank_weight_in_kilograms": [0] * 9},
        "runway_start": runway,
        "local_time": {"day_of_year": 305, "time_in_24_hours": 12.0},
        "weather": calm_clear_weather(lat, lon, elev),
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


def line_numbers(v):
    ax, ay, az = v[LINE_A]
    px, py, pz = v[LINE_P]
    fx, fy, fz = v[LINE_F]
    length = math.sqrt((px - ax) ** 2 + (py - ay) ** 2 + (pz - az) ** 2)
    return length, math.sqrt(fx * fx + fy * fy + fz * fz), py - ay


def hold_glider(v, heading, climb_theta):
    """Wings level on `heading`; pitch to climb_theta once flying (None: nose level)."""
    err = wrap180(heading - v[PSI])
    flying = v[AGL] > 1.5
    phi_cmd = clamp(1.0 * err, 15.0) if flying else 0.0
    roll = clamp(0.03 * (phi_cmd - v[PHI]) - 0.01 * v[P], 0.7)
    rudder = clamp(0.03 * err + 0.02 * v[BETA], 0.6)
    theta_cmd = 0.0 if climb_theta is None else climb_theta
    pitch = clamp(0.06 * (theta_cmd - v[THETA]) - 0.02 * v[Q], 0.6) if flying or climb_theta else 0.0
    return {YOKE[0]: pitch, YOKE[1]: roll, YOKE[2]: rudder}


def run_tug(api, args):
    stream = XPlaneStream(api, BASE)
    stream.wait_for(BASE, timeout=10.0)
    v, _ = stream.snapshot()
    length, force, _ = line_numbers(v)
    print(f"loaded: towing {v[TOWING]} line {length:.1f} m F {force:.0f} N; tug at "
          f"{v[TX]:.1f} {v[TY]:.1f} {v[TZ]:.1f} psi {v[TPSI]:.1f}; glider psi {v[PSI]:.1f}", flush=True)
    over = list(api.get(OVERRIDE_PATH))
    over[1] = 1
    api.set(OVERRIDE_PATH, over)
    atexit.register(lambda: api.set(OVERRIDE_PATH, [0] * len(over)))
    print(f"override_planepath now {api.get(OVERRIDE_PATH)[:3]}", flush=True)
    x0, y0, z0, psi = v[TX], v[TY], v[TZ], v[TPSI]
    fwd = (math.sin(math.radians(psi)), -math.cos(math.radians(psi)))  # (x, z) per metre
    heading = v[PSI]
    atexit.register(release, api)
    stream.set_many({name: 1 for name in OVERRIDES})
    api.command("sim/flight_controls/park_brake_release")
    rows, s, speed, t_prev, next_print = [], 0.0, 0.0, None, 0.0
    t_start = time.monotonic()
    while True:
        time.sleep(0.02)
        now = time.monotonic() - t_start
        dt = 0.0 if t_prev is None else now - t_prev
        t_prev = now
        if now > 3.0:  # three seconds still, to see the tug stays put under the override
            speed = min(args.tug_speed, speed + 1.5 * dt)
        s += speed * dt
        tug = {TX: x0 + fwd[0] * s, TY: y0, TZ: z0 + fwd[1] * s, TPSI: psi}
        v, _ = stream.snapshot()
        stream.set_many({**tug, **hold_glider(v, heading, None)})
        length, force, dy = line_numbers(v)
        lead = math.hypot(v[TX] - v[GX], v[TZ] - v[GZ])
        rows.append([round(now, 3), v[TOWING], round(speed, 2), round(s, 2), round(v[GS], 2),
                     round(v[IAS] * KT_TO_KMH, 1), round(v[AGL], 2), round(lead, 2),
                     round(v[TX] - tug[TX], 3), round(v[TZ] - tug[TZ], 3),
                     round(length, 2), round(force, 1), round(dy, 2)])
        if now >= next_print:
            next_print += 1.0
            print(f"{now:5.1f}s tug {speed:5.1f} m/s (read-back off by {v[TX] - tug[TX]:+.2f}, "
                  f"{v[TZ] - tug[TZ]:+.2f}) | glider gs {v[GS]:5.1f} m/s agl {v[AGL]:4.1f} | "
                  f"apart {lead:5.1f} m | line {length:5.1f} m F {force:6.0f} N towing {v[TOWING]}",
                  flush=True)
        if now > args.seconds or v[AGL] > 3.0:
            break
    api.command("sim/flight_controls/glider_tow_release")
    stream.close()
    return ["t", "towing", "tug_speed", "tug_s", "glider_gs", "ias_kmh", "agl", "apart_m",
            "tug_err_x", "tug_err_z", "line_m", "force_n", "dy"], rows


def run_winch(api, args):
    names = BASE + WINCH
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    v, _ = stream.snapshot()
    length, force, dy = line_numbers(v)
    print("winch: " + ", ".join(f"{n.split('/')[-1]} {v[n]:.1f}" for n in WINCH), flush=True)
    print(f"loaded: towing {v[TOWING]} line {length:.1f} m dy {dy:+.1f} F {force:.0f} N; "
          f"line_payload {v[LINE_P]} glider {v[GX]:.1f} {v[GY]:.1f} {v[GZ]:.1f}", flush=True)
    heading = v[PSI]
    atexit.register(release, api)
    stream.set_many({name: 1 for name in OVERRIDES})
    api.command("sim/flight_controls/park_brake_release")
    rows, next_print = [], 0.0
    t_start = time.monotonic()
    released = False
    airborne = False
    t_rel = None
    t_drv = None
    bhp = 300.0
    while True:
        time.sleep(0.02)
        now = time.monotonic() - t_start
        v, _ = stream.snapshot()
        ias = v[IAS] * KT_TO_KMH
        length, force, dy = line_numbers(v)
        ax, ay, az = v[LINE_A]
        px, py, pz = v[LINE_P]
        horiz = math.hypot(px - ax, pz - az)
        angle = math.degrees(math.atan2(ay - py, horiz))  # glider above the winch's end
        airborne = airborne or v[AGL] > 0.5
        if not airborne:
            climb = None if ias < 80 else 12.0
        else:
            climb = clamp(12.0 + 1.0 * v[AGL], 35.0)
            if ias < 95.0:
                climb = max(0.0, climb - 3.0 * (95.0 - ias))
        yoke = hold_glider(v, heading, climb)
        if climb is not None:
            yoke[YOKE[0]] = clamp(0.1 * (climb - v[THETA]) - 0.03 * v[Q], 0.8)
        if args.driver and now > 2.0 and airborne:
            # A winch driver: the winch's power for the glider's airspeed (105 km/h wanted), the
            # cable's speed free up to 75 kt.
            dt_drv = now - (t_drv or now)
            bhp = max(20.0, min(300.0, bhp + args.gain * (105.0 - ias) * dt_drv))
            yoke[WINCH[1]] = 75.0
            yoke[WINCH[3]] = bhp
        t_drv = now
        stream.set_many(yoke)
        rows.append([round(now, 3), v[TOWING], round(ias, 1), round(v[AGL], 2), round(v[THETA], 2),
                     round(v[PHI], 2), round(length, 2), round(force, 1), round(angle, 2),
                     round(px, 1), round(py, 1), round(pz, 1)] + [round(v[n], 2) for n in WINCH])
        if now >= next_print:
            next_print += 1.0
            print(f"{now:5.1f}s IAS {ias:5.1f} AGL {v[AGL]:6.1f} th {v[THETA]:+5.1f} | line {length:6.1f} m "
                  f"angle {angle:+5.1f} F {force:6.0f} N towing {v[TOWING]} | winch end "
                  f"{px:.0f} {py:.0f} {pz:.0f}", flush=True)
        if not released and v[AGL] > 5 and angle > args.release_angle:
            api.command("sim/flight_controls/winch_release")
            released = True
            print(f"{now:5.1f}s released at {angle:.0f} degrees, {v[AGL]:.0f} m", flush=True)
        if released and t_rel is None:
            t_rel = now
        if now > args.seconds or (released and now - t_rel > 8.0):
            break
    if not released:
        api.command("sim/flight_controls/winch_release")
    stream.close()
    return ["t", "towing", "ias_kmh", "agl", "theta", "phi", "line_m", "force_n", "angle",
            "px", "py", "pz"] + [n.split("/")[-1] for n in WINCH], rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("tug", "winch"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--seconds", type=float, default=40.0)
    parser.add_argument("--tug-speed", type=float, default=17.0, help="m/s, kept below lift-off")
    parser.add_argument("--release-angle", type=float, default=65.0)
    parser.add_argument("--no-start", action="store_true")
    parser.add_argument("--driver", action="store_true", help="winch: drive the power by airspeed")
    parser.add_argument("--gain", type=float, default=4.0, help="bhp per second per km/h")
    args = parser.parse_args(argv)
    api = XPlaneWebAPI(timeout=30.0)
    if not args.no_start:
        start(api, "tug" if args.what == "tug" else "winch")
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
